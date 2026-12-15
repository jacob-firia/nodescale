# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Base MockNode class for simulated IoT nodes.

Provides the foundation for all mock node types — connectivity loop,
feature-set state, OTA state machine, and the CoAP/UDP RPC handlers
that the in-memory mesh fixture talks to.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import logging
import math
import os
import time
from abc import ABC
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, Protocol

from src.core.devices.entities.power_entity import BATTERY_SOC_NOT_MEASURED
from src.core.shared import clock
from src.mesh.ack_protocol import REPORT_SEQ_PROP
from src.mesh.codec import coerce_outbound_properties
from src.mesh.feature_data import create_feature_data
from src.mesh.feature_encoder import ChangeDetect, PropType
from src.mesh.features_desc import NODE_SET, decode_message, encode_message, get_registry
from src.mesh.wire import REGISTER_PORT
from src.simulation.mock.behaviors.tag_scanner import TagScanner
from src.simulation.mock.core import bad_core, secure_node
from src.simulation.sim_random import sim_rng

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.mesh.coap_rpc import CoAPRPC
    from src.mesh.udp6_rpc import UDP6RPC
    from src.simulation.mock.network import MockNetwork

# Gateway registration UDP port. Real firmware hardcodes REGISTER_PORT
# (2113) because production gateways always bind there. Mock nodes honour
# MESH_UDP_PORT when set so that offset dev ports from a developer's .env
# reach the correct listener.
_GATEWAY_REGISTRATION_PORT = int(os.environ.get("MESH_UDP_PORT", REGISTER_PORT))
# A node's bound on the advertised registration spread (firmware/docs/GatewayProtocol.md).
_REGISTRATION_SPREAD_BOUND_SEC = 600

# The network name the node core is built with when its port names none of its own
# (WISUN_DEFAULT_NAME in firmware/net/net_mesh.h), which a node uses until it is told
# another with `wisun name <new>`.
DEFAULT_NETWORK_NAME = "NodeScale"

# The main processor's replies to `wisun name <new>` and `wisun name` (cmd_wisun in
# ports/wisun/node/net_wisun_mesh.c, word for word), with {name} where it prints the name. The
# "reboot to apply" is the firmware's text, not the truth: the node uses the
# new name at its next join, reboot or not.
WISUN_NAME_SET_REPLY = 'Network name set to "{name}" (saved to NVM3, reboot to apply)\r\n'
WISUN_NAME_GET_REPLY = "Network Name: {name}\r\n"

# The firmware holds the name in SL_WISUN_NETWORK_NAME_SIZE bytes and cuts a
# longer one to that, without an error.
_NETWORK_NAME_MAX = 32


class BatteryMonitor(Protocol):
    """The firmware battery gauge of a node that measures its battery."""

    def report_discharge_wh(self, wh: float) -> None: ...

    def get_soc(self) -> int: ...

    def set_soc(self, value: int) -> None: ...

    def tick(self, i_bat: float, dt: float) -> None: ...


class MockRpcError(Exception):
    """Sentinel raised by a mock RPC handler to inject a non-success CoAP response.

    Mirrors the path real firmware takes when it returns a 4.xx / 5.xx
    response — the in-memory mesh bus catches this and surfaces it as a
    response with the requested code, so ``MockCoAPRPC.send_rpc`` raises
    ``MeshNodeRpcError`` just as the real ``CoAPRPC.send_rpc`` does
    against a real device. Lives in ``src.simulation`` so the e2e bus and
    the mock-fleet handlers can share one sentinel without test code
    leaking into production imports.
    """

    def __init__(self, code: int, payload: bytes = b"") -> None:
        self.code = int(code)
        self.payload = payload
        super().__init__(f"MockRpcError(code={self.code}, payload={payload[:80]!r})")


def _get_loop_time() -> float:
    """Get event loop time safely, falling back to time.time() outside async context."""
    try:
        return asyncio.get_running_loop().time()
    except RuntimeError:
        return time.time()


log = logging.getLogger(__name__)


#: Radio-path quality bands as ``(weight, low_dbm, high_dbm)``.
#:
#: The gateway classifies a link ``good`` at or above -70 dBm, ``medium`` down
#: to -86, and ``poor`` below that (``classify_rssi``, which bands the percent
#: curve at 60/35). Each band here is kept 3 dB clear of those two boundaries so
#: ±2 dB of per-poll jitter can never move a node from one classification to
#: another — a weak-links overlay whose membership changed every few seconds
#: would mean nothing.
#:
#: The weights make most of the field healthy with a handful of marginal links,
#: which is what a commissioned site looks like. A uniform draw across the whole
#: band would make a third of every fleet "poor", so the overlay would always be
#: crowded and never mean anything.
_MESH_RSSI_BANDS = (
    (70, -67, -50),  # good
    (20, -83, -74),  # medium
    (10, -95, -90),  # poor
)

#: Per-poll drift around the baseline, in dB. Real links do move a little.
_MESH_RSSI_JITTER_DB = 2


def _draw_mesh_rssi_baseline() -> int:
    """Pick this node's resting signal strength, once, at construction."""
    weights = [band[0] for band in _MESH_RSSI_BANDS]
    _, low, high = sim_rng.choices(_MESH_RSSI_BANDS, weights=weights, k=1)[0]
    return sim_rng.randint(low, high)


def _prop_boot_value(fs_name: str, prop_name: str) -> Any:
    """The value a property boots with after a firmware power cycle.

    Uses the features_desc ``init_value`` when it is a Python literal; the
    ``_NO_INIT`` sentinel and C-constant strings (e.g. ``"FW_MAIN_VERSION"``)
    fall back to the type default, matching ``create_feature_data``.
    """
    prop = next(p for p in get_registry().features[fs_name].properties if p.name == prop_name)
    init = prop.init_value
    if isinstance(init, bool | int | float):
        return init
    return create_feature_data(fs_name)[prop_name]


# Deadband thresholds matching firmware property_changed() + float_changed_with_threshold()
_DEADBAND_THRESHOLDS: dict[ChangeDetect, float] = {
    ChangeDetect.EXACT: 0.0,
    ChangeDetect.DEADBAND_DEFAULT: 0.1,
    ChangeDetect.DEADBAND_1_0: 1.0,
}


def _float_changed(old: float, new: float, threshold: float) -> bool:
    """Check if a float value changed beyond threshold, with NaN handling.

    Matches firmware float_changed_with_threshold():
    - NaN == NaN → no change
    - NaN ↔ value → change
    - abs(new - old) > threshold → change
    """
    old_nan = math.isnan(old)
    new_nan = math.isnan(new)
    if old_nan and new_nan:
        return False
    if old_nan or new_nan:
        return True
    return abs(new - old) > threshold


class DifferentialSnapshot:
    """Snapshot-based differential update engine matching firmware data_model.c.

    After the first poll sends full state, subsequent polls only include
    properties that changed beyond per-property deadband thresholds.

    ``ack_protocol`` layers the diff acknowledgement on top of that: a ``reportSeq`` stamp and a
    retention mask that re-sends unacknowledged content. It defaults **off** so
    the class stays a pure change-detection engine — deadband, sparse-array and
    force-include behaviour can be asserted without a sequence number riding
    every diff, and without retention re-delivering the property under test.
    ``MockNode`` turns it on, so every simulated node speaks the protocol; the
    off setting doubles as a node without acknowledgement for mixed-fleet tests.
    """

    def __init__(self, *, ack_protocol: bool = False) -> None:
        self._snapshot: dict[str, dict[str, Any]] | None = None
        # Per-(feature_name, prop_name) opt-in for the firmware's sparse-array
        # delta wire form ``[mask, [values_at_set_bits]]``. Empty by default —
        # opted-in props emit sparse only when partially changed.
        self._emit_sparse: set[tuple[str, str]] = set()

        # ----- Diff acknowledgement -----
        # False emulates firmware without it: no reportSeq is stamped and no
        # retention happens, so a lost response strands the gateway as it does
        # with such firmware. Keeps an old node in a mixed e2e fleet.
        self._ack_protocol = ack_protocol
        # Stamped into every response and incremented per response, so each one
        # differs from the last. That is the point: it makes the node dirty by
        # construction, so a lost response is detectable rather than silent.
        self._report_seq = 0
        # Properties emitted but not yet acknowledged, re-sent on every response
        # until they are. Mirrors firmware's g_unacked[] — a mask held alongside
        # the snapshot, not a second snapshot. The snapshot still folds on
        # encode (the original bug); this is what makes that survivable.
        self._unacked: dict[str, set[str]] = {}

    def invalidate(self) -> None:
        """Force full state on next get (matches data_model_invalidate_snapshot())."""
        self._snapshot = None

    def acknowledge(self, ack_seq: int | None) -> bool:
        """Release the retention mask if ``ack_seq`` matches the last stamped one.

        A mismatch is not an error and not a no-op decision to revisit — it is
        the mechanism working. It means the response the gateway is confirming
        is not the one this node last sent, so something in between was lost,
        and the retained properties must ride the next response too.

        Returns True if the mask was released.
        """
        if not self._ack_protocol or ack_seq is None:
            return False
        if ack_seq != self._report_seq:
            return False
        self._unacked = {}
        return True

    @property
    def report_seq(self) -> int:
        """The sequence stamped into the most recent response."""
        return self._report_seq

    @property
    def unacked(self) -> dict[str, set[str]]:
        """Properties awaiting acknowledgement (read-only view for assertions)."""
        return {feature: set(props) for feature, props in self._unacked.items()}

    def _stamp_and_retain(
        self,
        diff: dict[str, dict[str, Any]],
        full_data: dict[str, dict[str, Any]],
    ) -> dict[str, dict[str, Any]]:
        """Re-include unacknowledged properties, then stamp the sequence.

        Retained properties are re-sent at their *current* value, not the value
        they held when first emitted — the node reads live state at encode time
        and has no memory of what the earlier attempt contained.
        """
        # reportSeq belongs to this layer alone. It arrives here because
        # create_feature_data() seeds every schema property, so the generated
        # data carries a constant 0 that reaches the diff on the boot path
        # (which deep-copies full state). Left alone it would enter the
        # retention mask as a phantom entry, and on a node emulating old
        # firmware it would go out on the wire as reportSeq=0 — which the
        # gateway would read as ack support, latching a node that has none.
        for feature in diff.values():
            feature.pop(REPORT_SEQ_PROP, None)

        if not self._ack_protocol:
            return {feature: props for feature, props in diff.items() if props}

        for feature_name, prop_names in self._unacked.items():
            live = full_data.get(feature_name)
            if not live:
                continue
            for prop_name in prop_names:
                if prop_name in live:
                    diff.setdefault(feature_name, {}).setdefault(prop_name, live[prop_name])

        # Everything going out is now unacknowledged. Recorded before the
        # sequence is added: the sequence is not a retained property, it is
        # regenerated on every response by definition.
        self._unacked = {feature: set(props) for feature, props in diff.items() if props}

        self._report_seq = (self._report_seq + 1) & 0xFFFF
        diff.setdefault(NODE_SET, {})[REPORT_SEQ_PROP] = self._report_seq
        return diff

    def configure_emit_sparse(
        self,
        feature_name: str,
        prop_name: str,
        on: bool = True,  # noqa: FBT001, FBT002
    ) -> None:
        """Opt a single array property in or out of sparse-delta wire form.

        When opted in, compute_differential emits ``[mask, [values]]`` for
        that property if it changed at fewer than every index. Mirrors the
        firmware encoder gate (count>0, count<len, mask non-zero, mask non-full).
        """
        key = (feature_name, prop_name)
        if on:
            self._emit_sparse.add(key)
        else:
            self._emit_sparse.discard(key)

    def compute_differential(  # noqa: C901
        self,
        full_data: dict[str, dict[str, Any]],
        *,
        force_include: dict[str, set[str]] | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Compare full_data against snapshot, return only changed properties.

        On first call (or after invalidate), stores snapshot and returns full_data.
        On subsequent calls, returns only properties that changed beyond their
        per-property deadband threshold.

        ``force_include`` (optional): ``{feature_name: set(prop_name)}`` — properties
        listed here are always emitted regardless of deadband, mirroring firmware
        ``data_model.c:149-187`` ondemand_targets handling.

        Selective snapshot update (firmware ``update_snapshot_selective``,
        ``data_model.c:327``): only properties present in the emitted diff have their
        snapshot entries refreshed. Unsent properties retain their prior snapshot
        baseline so slow drift eventually crosses the deadband against the last
        reported value — not against the current drifting value.
        """
        if self._snapshot is None:
            self._snapshot = copy.deepcopy(full_data)
            # The boot full report is as losable as any other, so it arms the
            # retention mask too — this is the case the gateway relies on in place of a
            # boot counter.
            return self._stamp_and_retain(copy.deepcopy(full_data), full_data)

        registry = get_registry()
        diff: dict[str, dict[str, Any]] = {}
        # Collect per-property snapshot updates; applied after the loop so a
        # partially-emitted feature set leaves un-emitted props intact in the snapshot.
        snapshot_updates: dict[str, dict[str, Any]] = {}

        for feature_name, props in full_data.items():
            feature_set = registry.features.get(feature_name)
            forced_props = force_include.get(feature_name, set()) if force_include else set()

            if feature_set is None:
                # Unknown feature — include everything, fully update snapshot
                diff[feature_name] = dict(props)
                snapshot_updates[feature_name] = copy.deepcopy(props)
                continue

            old_props = self._snapshot.get(feature_name, {})
            changed_props: dict[str, Any] = {}
            snapshot_for_feature: dict[str, Any] = {}

            for prop_name, new_value in props.items():
                descriptor = feature_set.get_prop_by_name(prop_name)
                old_value = old_props.get(prop_name)
                is_forced = prop_name in forced_props

                if old_value is None or descriptor is None:
                    # New property or unknown descriptor — always include
                    changed_props[prop_name] = new_value
                    snapshot_for_feature[prop_name] = copy.deepcopy(new_value)
                    continue

                threshold = _DEADBAND_THRESHOLDS.get(descriptor.change_detect, 0.0)

                if descriptor.prop_type == PropType.FLOAT:
                    changed = _float_changed(old_value, new_value, threshold)
                    if changed or is_forced:
                        changed_props[prop_name] = new_value
                        snapshot_for_feature[prop_name] = new_value

                elif descriptor.prop_type == PropType.FLOAT_ARRAY:
                    changed = _array_changed(old_value, new_value, threshold)
                    if not (changed or is_forced):
                        continue
                    sparse_key = (feature_name, prop_name)
                    if (
                        sparse_key in self._emit_sparse
                        and len(old_value) == len(new_value)
                        and len(new_value) > 0
                        and not is_forced  # forced reads always send the full array
                    ):
                        mask = 0
                        for i, (o, n) in enumerate(zip(old_value, new_value, strict=False)):
                            if _float_changed(o, n, threshold):
                                mask |= 1 << i
                        full_mask = (1 << len(new_value)) - 1
                        count = mask.bit_count()
                        if count > 0 and count < len(new_value) and mask != full_mask:
                            values = [new_value[i] for i in range(len(new_value)) if (mask >> i) & 1]
                            changed_props[prop_name] = [mask, values]
                            # Sparse snapshot: only refreshed indices update;
                            # un-masked indices retain the last reported baseline.
                            merged = list(old_value)
                            for i in range(len(new_value)):
                                if (mask >> i) & 1:
                                    merged[i] = new_value[i]
                            snapshot_for_feature[prop_name] = merged
                        else:
                            # Empty or full mask → fall back to full array
                            changed_props[prop_name] = list(new_value)
                            snapshot_for_feature[prop_name] = list(new_value)
                    else:
                        # Not opted in to sparse, length changed, or forced read
                        changed_props[prop_name] = list(new_value)
                        snapshot_for_feature[prop_name] = list(new_value)

                else:
                    # Bool / int / enum — exact equality
                    if new_value != old_value or is_forced:
                        changed_props[prop_name] = new_value
                        snapshot_for_feature[prop_name] = new_value

            if changed_props:
                diff[feature_name] = changed_props
            if snapshot_for_feature:
                snapshot_updates[feature_name] = snapshot_for_feature

        # Apply selective snapshot updates — only emitted properties refresh their baseline
        for feature_name, prop_updates in snapshot_updates.items():
            self._snapshot.setdefault(feature_name, {}).update(prop_updates)

        # Retention runs after the snapshot fold, deliberately. The fold is the
        # original defect — the node forgets it changed a property the moment
        # it encodes one — and the acknowledgement does not remove it. The mask is a
        # separate record of what has not been confirmed, which is what makes
        # the fold survivable.
        return self._stamp_and_retain(diff, full_data)


def _array_changed(old: list[float], new: list[float], threshold: float) -> bool:
    """Element-wise float array comparison with deadband."""
    if len(old) != len(new):
        return True
    return any(_float_changed(o, n, threshold) for o, n in zip(old, new, strict=False))


def _decode_ondemand_targets(raw: dict[int, list[int]]) -> dict[str, set[str]]:
    """Decode int-keyed ondemand_targets map to ``{feature_name: set(prop_name)}``.

    The gateway sends ``{fkey: [pkey, ...]}`` per ``src/mesh/gateway.py:589-607``.
    Uses the same registry the codec uses so feature/property name resolution
    matches ``encode_message`` / ``decode_message`` round-trips.

    Returns an empty dict for unrecognized keys rather than raising — firmware
    skips unknown keys silently per ``net_mon.c:611-636``.
    """
    registry = get_registry()
    decoded: dict[str, set[str]] = {}
    for fkey, pkeys in raw.items():
        try:
            feature_set = registry.features_by_key.get(int(fkey))
        except (ValueError, TypeError):
            continue
        if feature_set is None:
            continue
        names: set[str] = set()
        for pkey in pkeys:
            try:
                prop = feature_set.get_prop_by_key(int(pkey))
            except (ValueError, TypeError):
                continue
            if prop is not None:
                names.add(prop.name)
        if names:
            decoded[feature_set.name] = names
    return decoded


@dataclass
class NodeState:
    """Serializable node state for control plane queries."""

    device_id: str
    node_type: str
    online: bool = True
    uptime_seconds: int = 0
    lamp_status: str = "GREEN"
    alarms_active: int = 0
    alarms_rtn: int = 0
    firmware_main_cur: float = 0.2
    firmware_main_set: float = 0.0
    firmware_main_pct: int = 0
    firmware_coproc_cur: float = 0.0
    firmware_coproc_set: float = 0.0
    firmware_coproc_pct: int = 0
    temperatures: dict[str, float] = field(default_factory=dict)
    #: The node kind's own readings, by name, after the common ones.
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert to JSON-serializable dictionary."""
        return {
            "id": self.device_id,
            "type": self.node_type,
            "online": self.online,
            "uptime_seconds": self.uptime_seconds,
            "lamp_status": self.lamp_status,
            "alarms_active": self.alarms_active,
            "alarms_rtn": self.alarms_rtn,
            "firmware": {
                "main_cur": self.firmware_main_cur,
                "main_set": self.firmware_main_set,
                "main_pct": self.firmware_main_pct,
                "coproc_cur": self.firmware_coproc_cur,
                "coproc_set": self.firmware_coproc_set,
                "coproc_pct": self.firmware_coproc_pct,
            },
            # JSON has no NaN: a broken sensor reads null, as pins write it.
            "temperatures": {
                channel: None if math.isnan(value) else value for channel, value in self.temperatures.items()
            },
            **self.extra,
        }


class MockNode(ABC):  # noqa: B024
    """Base class for simulated IoT sensor nodes.

    Provides common functionality:
    - UDP advertisement handling and registration
    - CoAP RPC handling for 'get' requests
    - Firmware update simulation (OTA)
    - Alarm configuration loading
    - State serialization for control plane

    Subclasses should override:
    - _generate_feature_data() to return appropriate feature sets
    - node_type property to identify the node type
    """

    # Class-level interface name (set by network orchestrator)
    gateway_interface: str = "lo"

    #: Builds the battery monitor the node runs, called with
    #: ``instance_id=<node id>``. A pack's node kinds may set it to a monitor of
    #: their own (a product's firmware monitor, say), so their SoC comes from
    #: it. None, the default, models an image with no battery monitor, as a
    #: NodeScale node with no battery application is: pwr stays at its initial
    #: values with batSoc = PWR_BATSOC_NOT_MEASURED.
    battery_monitor: ClassVar[Callable[..., BatteryMonitor] | None] = None

    def __init__(
        self,
        device_id: str,
        coap_rpc: CoAPRPC | None = None,
        udp_rpc: UDP6RPC | None = None,
        *,
        tag_scanning: bool = False,
        offline: bool = False,
        initial_coproc_version: float = 0.0,
    ):
        """Initialize a MockNode.

        Args:
            device_id: Unique identifier for this node (e.g., "tst_node-1")
            coap_rpc: CoAP RPC instance for communication (optional for standalone)
            udp_rpc: UDP RPC instance for discovery (optional for standalone)
            tag_scanning: Enable BLE asset-tag scanning capability (default False)
            offline: Start the node in the offline state. Multicast registration
                still happens (so the gateway sees the device exist), but every
                CoAP poll raises ConnectionError so the gateway marks it offline.
            initial_coproc_version: Starting value for fw_coproc_cur. Defaults to 0.0,
                the "coprocessor never reported" sentinel that matches real firmware
                behaviour and that the unit tests rely on. Local-dev scenarios
                should pass a non-zero baseline (e.g. 0.1) so the gateway can
                actually trigger coprocessor OTAs against simulated nodes.
        """
        self.device_id = device_id
        self.rpc = coap_rpc
        self.udp_rpc = udp_rpc
        self.last_adv_hash: str | None = None
        # True while a registration waits out its delay. Updated firmware holds
        # at most one: an advertisement that arrives meanwhile does not queue
        # another, which a spread longer than the advertisement interval
        # would otherwise pile up.
        self._registration_pending = False

        # Simulated device state
        self._start_time = _get_loop_time()
        self._online = not offline

        # State tracking for desired properties
        self.id_mode = False  # Node identify (node.do_id) mode
        self.led_a1_state = False  # Node LED A1 state
        # A2 and B1 are RW like A1 and are held the same way, never re-rolled
        # per poll: a gateway write to a value that changes on its own could
        # never converge, and the retry engine would keep re-sending it.
        # `node.ledB1` is the inert property a hardware check writes, so it is
        # also the one most likely to be tried locally first.
        self.led_a2_state = False
        self.led_b1_state = False

        # GPS location (decimicrodegrees for lat/lon, mm for elevation)
        self.lat = 0
        self.lon = 0
        self.elevation = 0

        # This node's radio path, drawn once, so signal quality is a property of
        # the node rather than of the *poll*: the weak-links overlay and the
        # per-node reliability rows both classify on it, and a value re-rolled
        # per poll would show a different fleet every few seconds. A real link
        # does drift, but by a few dB — so a fixed baseline with small jitter is
        # the stabler *and* the more faithful model.
        self._mesh_rssi_baseline: int = _draw_mesh_rssi_baseline()

        # Coprocessor BLE antenna selection (RW_NV): 0=external (firmware default), 1=internal
        self.coproc_ant = 0

        # Each radio's transmit power, dBm (RW_NV), from their boot values.
        self.tx_pwr_main = int(_prop_boot_value(NODE_SET, "txPwrMain"))
        self.tx_pwr_coproc = int(_prop_boot_value(NODE_SET, "txPwrCoproc"))

        # In-service flag (RW_NV). False is the firmware boot value: a device
        # nobody has commissioned reports not-commissioned, and because this is
        # NV it survives a power cycle rather than reverting — which is the
        # whole reason the gateway can trust it as a persistent goal.
        self.commissioned = False

        # Previous alarm state for RTN detection
        self.previous_active_bitmask = 0

        # Persistent RTN bitmask (cleared only via alarms_ack)
        self.alarms_rtn_persistent = 0

        # Broadcast status word from Gateway advertisements (flags the packs set)
        self.mcast_status: int = 0

        # Differential snapshot engine with the diff acknowledgement protocol
        # (matches firmware data_model.c): every response carries
        # ``node.reportSeq`` and unacknowledged content is kept until the
        # gateway echoes the sequence back.
        self._diff_snapshot = DifferentialSnapshot(ack_protocol=True)

        # What the gateway last echoed in the ack slot, and how many of those
        # echoes actually released the retention mask. Tests assert on these to
        # tell "the twin converged because the ack loop worked" apart from "the
        # twin converged because some other mechanism papered over it" — the
        # two look identical from the twin alone.
        self.last_ack_received: int | None = None
        self.ack_release_count = 0

        # Test-injected property overrides (applied on top of generated data in handle_get)
        self._property_overrides: dict[str, dict[str, Any]] = {}
        # Deadline of an in-progress reboot window, or None. Checked by the
        # ``online`` getter so the node comes back when the clock passes it —
        # a sleeping task would never wake under the TestClock, whose sleep()
        # is a no-op and whose time only moves on an explicit advance.
        self._reboot_until: float | None = None
        # Set by simulate_wisun_cycle: the node owes the gateway a registration
        # because it left and rejoined the PAN. Flushed on the first request it
        # answers after the window, which is when a real node's register would
        # be arriving anyway. Not fired from the deadline check itself: that
        # runs inside a property getter, and a getter that spawns tasks is a
        # side effect nobody reading `if node.online:` would expect.
        self._rejoin_owed: bool = False

        # Test-injected raw wire properties: {feature_key: {prop_key: value}}
        # merged into every get/fget response AFTER schema encoding, so the
        # keys deliberately bypass features_desc.py. Simulates a node whose
        # firmware emits property keys this gateway's schema doesn't know
        # (newer firmware, or since-retired keys).
        self._extra_wire_properties: dict[int, dict[int, Any]] = {}

        # One-shot CoAP response override for the next ``cmd`` RPC. When set
        # to a (code, payload) tuple, ``handle_cmd`` raises ``MockRpcError``
        # so the in-memory bus surfaces the chosen non-success response. The
        # override is consumed on first use, restoring normal echo behaviour
        # on the next call.
        self._next_command_response: tuple[int, bytes] | None = None
        # The generation of the last ``cmd`` answered, the ``seq`` of its
        # reply's ``[seq, more, text]`` chunk, as firmware counts it.
        self._cli_seq = 0

        # The node's Wi-SUN network name, as `wisun name` reads and sets it.
        # Set at once, as firmware sets its in-memory and saved copy at once;
        # nothing here rejoins, as nothing in firmware does either.
        self.network_name = DEFAULT_NETWORK_NAME
        # A secure build answers only mesh-read lines over the mesh (secure_node.py).
        self.secure_build = False

        # Firmware state tracking
        self.fw_main_cur = 0.2
        self.fw_main_set = 0.0
        self.fw_main_pct = 0
        # Default 0.0 preserves the "coprocessor firmware version never reported" sentinel
        # for the unit tests (real firmware blocks coprocessor DFU until the device
        # has reported its current version). Scenarios opt out via initial_coproc_version
        # to make coprocessor OTAs runnable in local dev.
        self.fw_coproc_cur = initial_coproc_version
        self.fw_coproc_set = 0.0
        self.fw_coproc_pct = 0
        # OTA state reporting (fw_ota_state_t / fw_ota_err_t wire values):
        # the node reports what it is doing; fw*set are gateway-owned goals
        # the (mock) firmware never writes.
        self.fw_main_sta = 0  # 0=IDLE 1=DOWNLOADING 2=ARMED 3=COMMITTING 4=ERROR
        self.fw_main_arm = 0.0  # version of the main image held armed (0.0 = none)
        self.fw_main_err = 0
        self.fw_coproc_sta = 0
        self.fw_coproc_err = 0
        self._ota_state = "idle"
        self._ota_processor: str | None = None
        self._ota_task: asyncio.Task[Any] | None = None
        self._main_commit_task: asyncio.Task[Any] | None = None
        self.bad_core: bad_core.BadCore | None = None  # a core that never confirms (bad_core.py)

        # Remote reboot (reboot-window e2e support)
        self._reboot_task: asyncio.Task[Any] | None = None
        self.reboot_offline_duration = 2.0

        # OTA timing configuration
        self.ota_download_duration = 8.0
        self.ota_reboot_duration = 2.0

        # OTA transfer holdoff (real device: TFTP_MGR_HOLDOFF_SEC = 5)
        self.OTA_HOLDOFF_SECONDS = 5.0
        self._ota_cooldown_until = 0.0

        # Battery simulation state (stateful across polls)
        # The battery monitor, when a node kind sets one, counts coulombs as
        # its firmware does; analog fields (vBat, iBat, etc.) are kept for drift
        # simulation.
        self._sil_battery: BatteryMonitor | None = None
        self._battery_soc = BATTERY_SOC_NOT_MEASURED
        battery_monitor = type(self).battery_monitor
        if battery_monitor is not None:
            self._sil_battery = battery_monitor(instance_id=device_id)
            # Deplete from full by a random amount so nodes start at varied SoC
            initial_discharge_wh = sim_rng.uniform(7.5, 90.0)  # 5%-60% of 150 Wh
            self._sil_battery.report_discharge_wh(initial_discharge_wh)
            self._battery_soc = self._sil_battery.get_soc()
        self._battery_vbat: float = round(sim_rng.uniform(24.0, 27.5), 2)
        self._battery_ibat: float = round(sim_rng.uniform(0.0, 1.5), 2)
        self._battery_vin: float = round(sim_rng.uniform(34.0, 40.0), 2)
        self._battery_tmp: float = round(sim_rng.uniform(22.0, 32.0), 1)
        self._last_power_poll_time: float = _get_loop_time()

        # batSocSet pending override (set by _process_desired_properties; consumed + cleared by _generate_power_data)
        self._pending_bat_soc_set: int | None = None
        # A pack a test has put the node on (hold_pack); None while the model runs free.
        self._held_soc: int | None = None
        self._held_v_bat: float | None = None
        self._soc_before_hold: int | None = None
        self._v_bat_before_hold: float | None = None

        # Received-writes ledger: every desired-property write delivered to
        # this node over the mesh, in arrival order. Lets tests assert what
        # the "firmware" actually received — including the negative ("no
        # CoAP write carried do_id") — without trusting the gateway twin's
        # own bookkeeping. Bounded so a long-running sim can't grow it
        # unboundedly; cleared by the reset command.
        self._received_writes: list[dict[str, Any]] = []

        # Register handlers if RPC instances provided
        if udp_rpc:
            udp_rpc.register_handler("advertisement", self.handle_advertisement)
        if coap_rpc:
            # The get verb goes through the ack wrapper; fget deliberately does
            # not. See _handle_get_verb.
            coap_rpc.register_handler("get", self._handle_get_verb)
            coap_rpc.register_handler("fget", self.handle_fget)
            coap_rpc.register_handler("cmd", self._handle_cmd_verb)
            coap_rpc.register_handler("tst", self.handle_tst)

        # Alarm rules (none here; see the hook)
        self._load_default_alarm_configs()

        # Optional asset-tag scanning capability (firmware-matched defaults).
        self._tag_scanner: TagScanner | None = TagScanner() if tag_scanning else None

        log.info(f"[{self.device_id}] MockNode initialized")

    def configure_emit_sparse(
        self,
        feature_name: str,
        prop_name: str,
        on: bool = True,  # noqa: FBT001, FBT002
    ) -> None:
        """Delegate to this node's DifferentialSnapshot opt-in registry.

        Opts a single array property in or out of the firmware's sparse-delta
        wire form ``[mask, [values_at_set_bits]]`` for partially-changed
        arrays. Used by the scenario loader to drive sparse emission per node.
        """
        self._diff_snapshot.configure_emit_sparse(feature_name, prop_name, on)

    @property
    def node_type(self) -> str:
        """Return the node type identifier (generic default; overridden per kind)."""
        return "generic"

    @property
    def uptime_start(self) -> float:
        """Get the uptime start time."""
        return self._start_time

    @uptime_start.setter
    def uptime_start(self, value: float) -> None:
        """Set the uptime start time (used for OTA reboot simulation)."""
        self._start_time = value

    @property
    def online(self) -> bool:
        """Check if node is online.

        Ends an expired reboot window as a side effect: a test that advances
        the clock past the deadline sees the node back without having to poll
        it or run a background task.
        """
        if self._reboot_until is not None and clock.epoch() >= self._reboot_until:
            self._reboot_until = None
            self._online = True
        return self._online

    @online.setter
    def online(self, value: bool) -> None:
        """Set online status. An explicit assignment cancels any reboot window.

        Either direction cancels it, because either is a statement of intent
        that outranks a pending timer: ``offline()`` during a reboot window
        must mean the node stays dark, not that it comes back when the window
        happens to elapse. ``simulate_reboot_window`` assigns ``_online``
        directly for exactly this reason — it is setting the window, not
        overriding one.
        """
        self._reboot_until = None
        self._online = value

    # Received-writes ledger cap — generous for tests, bounded for long sims.
    _RECEIVED_WRITES_CAP = 1000

    def _record_received_writes(self, desired: dict[str, Any]) -> None:
        """Append every property in a delivered desired-props payload."""
        ts = time.time()
        for feature_set, props in desired.items():
            if not isinstance(props, dict):
                continue
            for prop_name, value in props.items():
                self._received_writes.append(
                    {
                        "feature_set": feature_set,
                        "property": prop_name,
                        "value": value,
                        "ts": ts,
                    }
                )
        overflow = len(self._received_writes) - self._RECEIVED_WRITES_CAP
        if overflow > 0:
            del self._received_writes[:overflow]

    @property
    def received_writes(self) -> list[dict[str, Any]]:
        """Copy of the desired-property writes this node has received."""
        return list(self._received_writes)

    def clear_received_writes(self) -> None:
        """Empty the received-writes ledger (reset verb + dev endpoint)."""
        self._received_writes.clear()

    def join_network(self, network: MockNetwork) -> None:  # noqa: B027 -- intentionally an opt-in hook, not abstract
        """Called once a mock network has built this node from a scenario, before it is registered.

        A node kind that shares an object with the rest of the fleet (a
        provider every node of its kind reads, say) takes it here, with
        ``network.shared``. The base node shares nothing.
        """

    def reset_state(self) -> None:  # noqa: B027 -- intentionally an opt-in hook, not abstract
        """Return any node-owned simulation state to its scenario defaults.

        Deliberately a concrete no-op rather than ``@abstractmethod`` (which is
        what B027 asks for): most node types own no state beyond the base class's
        and have nothing to add here, so making it abstract would force every
        subclass to write an empty override.

        The generic reset handles what the base class owns — property
        overrides, alarm bits, uptime, tag observations. A subclass backed by
        something with its own memory must override this, or writes that go
        through the real mesh path rather than through a test override will
        outlive every reset: they never touched `_property_overrides`, so
        clearing that dictionary does not undo them.

        No-op by default; nodes with no state beyond the base class's are
        already fully reset by the time this is called.
        """

    def hold_pack(self, *, soc: int, v_bat: float | None = None) -> None:
        """Put the node on a pack in a given condition until ``release_pack()``.

        ``soc`` is written into the node's gauge, its firmware battery monitor
        (``battery_monitor``), the way a ``batSocSet`` write does, and written again on
        every poll so charging cannot walk it away. So ``batSoc`` and the LOWBATT
        rule both read it. ``v_bat``, when given, is the pack's terminal
        voltage: the node reports it without drift, and a node whose firmware
        samples the pack itself is
        given it as that sample. Left out, the pack voltage runs as modelled,
        from where it was before any held voltage.
        """
        if self._sil_battery is None:
            msg = f"{self.device_id} measures no battery; there is no pack to hold"
            raise ValueError(msg)
        if self._held_soc is None:
            self._soc_before_hold = self._sil_battery.get_soc()
        self._held_soc = min(max(int(soc), 0), 100)
        self._sil_battery.set_soc(self._held_soc)
        self._battery_soc = self._sil_battery.get_soc()
        if v_bat is not None:
            if self._held_v_bat is None:
                self._v_bat_before_hold = self._battery_vbat
            self._battery_vbat = v_bat
        else:
            self._release_v_bat()
        self._held_v_bat = v_bat

    def release_pack(self) -> None:
        """Let go of a held pack: the gauge and the voltage go back to where the hold found them."""
        if self._held_soc is None or self._sil_battery is None:
            return
        if self._soc_before_hold is not None:
            self._sil_battery.set_soc(self._soc_before_hold)
            self._battery_soc = self._sil_battery.get_soc()
        self._release_v_bat()
        self._held_soc = None
        self._held_v_bat = None
        self._soc_before_hold = None

    def _release_v_bat(self) -> None:
        if self._held_v_bat is not None and self._v_bat_before_hold is not None:
            self._battery_vbat = self._v_bat_before_hold
        self._v_bat_before_hold = None

    @property
    def held_v_bat(self) -> float | None:
        """The pack voltage a test is holding the node at, or None."""
        return self._held_v_bat

    # Non-NV writable props the base mock models, mapped to the attribute
    # holding their firmware-RAM copy. ``reboot()`` restores each to its
    # features_desc boot value. NV props (lat/lon/elevation, coprocAnt, txPwr*, fw*set,
    # a node kind's own power settings) model NVRAM and survive a power cycle, so they are
    # deliberately absent. The table-driven test in
    # tests/unit/simulation/mock/core/test_power_cycle_reboot.py checks every
    # entry against the registry, so an entry can never silently point at an
    # NV or read-only prop.
    _VOLATILE_PROP_ATTRS: ClassVar[dict[tuple[str, str], str]] = {
        (NODE_SET, "do_id"): "id_mode",
        (NODE_SET, "ledA1"): "led_a1_state",
        (NODE_SET, "ledA2"): "led_a2_state",
        (NODE_SET, "ledB1"): "led_b1_state",
    }

    def reboot(self) -> None:
        """Model an honest firmware power cycle.

        Firmware RAM resets: non-NV writable props return to their
        features_desc boot values, a latched ``rebootTmo`` countdown dies
        with the old boot, the pending ``batSocSet`` one-shot is dropped,
        and ``node.uptime`` restarts from zero. Modeled NVRAM survives:
        lat/lon/elevation, coprocAnt, txPwr* and fw*set keep their
        written values. Test-injected property overrides also survive —
        they model physical conditions (temperatures, faults), not
        firmware memory. Connectivity is untouched; callers wanting a
        dark window compose this with the online toggle.
        """
        task = self._reboot_task
        # Detach before cancelling: _run_reboot_lifecycle's cancel handler
        # keys "node dies instead of rebooting" (cancel_pending_reboot) off
        # the task still being attached.
        self._reboot_task = None
        if task is not None:
            try:
                current = asyncio.current_task()
            except RuntimeError:
                current = None
            if task is not current:
                task.cancel()

        for (fs_name, prop_name), attr in self._VOLATILE_PROP_ATTRS.items():
            setattr(self, attr, _prop_boot_value(fs_name, prop_name))
        self._pending_bat_soc_set = None
        self._start_time = _get_loop_time()
        self._diff_snapshot.invalidate()
        log.info(f"[{self.device_id}] power-cycle reboot complete")

    async def simulate_port_closed(self) -> None:
        """Make this node refuse new CoAP requests with ECONNREFUSED.

        Mirrors the production failure mode where a node has restarted, its
        old socket is gone, and new datagrams elicit ICMPv6 Port Unreachable.
        Production aiocoap wraps the resulting OSError(ECONNREFUSED) in
        ``aiocoap.error.NetworkError``; the in-memory mesh bus reproduces
        the same cause-chain shape so ``stuck_transport_errno`` walks it
        identically. Used by e2e tests that exercise the stuck-transport
        fast path (this verb is the e2e driver of the errno helper).

        Async to match ``FaultNode.simulate_econnrefused`` and leave room
        for an awaited socket-shutdown path if the in-memory bus ever grows
        one. No-op if no CoAP RPC is wired (standalone diagnostic mode).
        """
        if self.rpc is not None:
            # MockCoAPRPC carries the close_port() hook; the production
            # CoAPRPC wrapper does not, so this method is e2e/test-only.
            close = getattr(self.rpc, "close_port", None)
            if close is not None:
                close()

    async def simulate_unreachable(self) -> None:
        """Make this node unreachable so RPCs raise a bare NetworkError.

        Distinct from ``simulate_port_closed`` — that path produces a
        ``NetworkError`` whose ``__cause__`` is ``OSError(ECONNREFUSED)``,
        which the gateway's stuck-transport fast path keys off of. This
        path raises a bare ``aiocoap.error.NetworkError`` with no
        OSError cause-chain, mirroring transient mesh hiccups (DNS lookup
        failed, host unreachable, etc.). ``MeshService.send_command``
        translates that into ``MeshTransportError`` -> HTTP 502.

        Async to match ``simulate_port_closed`` for symmetry. No-op if no
        CoAP RPC is wired (standalone diagnostic mode).
        """
        if self.rpc is not None:
            # MockCoAPRPC carries the mark_unreachable() hook; the production
            # CoAPRPC wrapper does not, so this method is e2e/test-only.
            mark = getattr(self.rpc, "mark_unreachable", None)
            if mark is not None:
                mark()

    def simulate_response_loss(self, count: int = 1) -> None:
        """Lose the next ``count`` RPC responses after full node processing.

        Unlike ``simulate_port_closed``/``simulate_unreachable`` (which
        reject the request before it reaches this node), the request IS
        processed — desired properties apply and the differential snapshot
        advances — but the gateway sees a timeout. This reproduces the
        firmware lost-diff failure mode: the snapshot advances on response
        encode, so the values carried by the lost response are never
        re-reported by a subsequent plain get. No-op if no CoAP RPC is
        wired (standalone diagnostic mode).
        """
        if self.rpc is not None:
            # MockCoAPRPC carries the drop_responses() hook; the production
            # CoAPRPC wrapper does not, so this method is e2e/test-only.
            drop = getattr(self.rpc, "drop_responses", None)
            if drop is not None:
                drop(count)

    def simulate_link_quality(
        self,
        *,
        loss_rate: float = 0.0,
        delay_range: tuple[float, float] | None = None,
    ) -> None:
        """Degrade this node's link: lose a fraction of responses, delay the rest.

        Unlike ``simulate_response_loss``, which drops an exact number of
        responses, this is a standing property of the link — every RPC to
        this node rolls against ``loss_rate`` and waits a delay drawn from
        ``delay_range``. Both come from the seeded simulation generator, so
        a given seed produces the same losses in the same order.

        No-op if no CoAP RPC is wired (standalone diagnostic mode).
        """
        if self.rpc is not None:
            set_quality = getattr(self.rpc, "set_link_quality", None)
            if set_quality is not None:
                set_quality(loss_rate=loss_rate, delay_range=delay_range)

    async def simulate_silent_write_drop(self, dotted: str) -> None:
        """ACK writes to ``"featureSet.prop"`` and then ignore them.

        The firmware answers 2.05 Changed, so the gateway marks the write
        applied, but the node keeps reporting the old value forever — the
        "twin wins" failure. Implemented by freezing the property at its
        current reported value, which ``_apply_property_overrides`` reasserts
        after every ``_generate_feature_data``.

        Nothing here is asynchronous; the coroutine exists because the chaos
        harness awaits every fault uniformly.
        """
        feature_set, _, prop = dotted.partition(".")
        if not prop:
            msg = f"expected 'featureSet.prop', got {dotted!r}"
            raise ValueError(msg)
        try:
            current = self._generate_feature_data().get(feature_set, {}).get(prop, 0)
        except Exception:  # noqa: BLE001
            current = 0
        self._property_overrides.setdefault(feature_set, {})[prop] = current

    async def simulate_reboot_window(self, *, duration_sec: float = 30.0) -> None:
        """Go dark now and come back once ``duration_sec`` has elapsed.

        Returns immediately. Recovery is by deadline rather than by a
        scheduled task, so a test drives it with ``advance_time`` instead of
        waiting — and a window that never elapses leaves the node down, which
        is the honest outcome rather than a silent early return.
        """
        self._online = False
        self._reboot_until = clock.epoch() + duration_sec

    async def simulate_unsolicited_reregistration(self) -> None:
        """Re-register with the gateway unprompted, as firmware does on rejoin.

        Sends the real wire form (``["register", [device_id]]``) into the
        gateway's UDP endpoint, so any wired rejoin dispatcher fires exactly
        as it would in the field. No-op if no UDP transport is wired.

        The datagram's source address must be this node's own bind, because
        the gateway re-derives the node's CoAP URI from it on every register.
        Sending some other address silently re-points the gateway at an
        endpoint nobody is listening on, and every subsequent poll times out
        forever -- a node that answers perfectly well while the gateway calls
        it dead. The unicast path in the mock bus passes ``self._bind`` for
        exactly this reason; this verb matches it rather than naming an
        address of its own.
        """
        if self.udp_rpc is None:
            return
        import cbor2

        deliver = getattr(self.udp_rpc, "_deliver_to_handler", None)
        get_endpoint = getattr(self.udp_rpc, "get_registration_endpoint", None)
        source_addr = getattr(self.udp_rpc, "_bind", None)
        if deliver is None or get_endpoint is None or source_addr is None:
            return
        endpoint = get_endpoint()
        if endpoint is None:
            return
        payload = cbor2.dumps(["register", [self.device_id]])
        await deliver(endpoint, payload, source_addr)

    async def _flush_owed_rejoin(self) -> None:
        """Send the registration owed by a completed Wi-SUN cycle, once."""
        if not self._rejoin_owed:
            return
        self._rejoin_owed = False
        await self.simulate_unsolicited_reregistration()

    async def simulate_wisun_cycle(self, *, duration_sec: float = 60.0) -> None:
        """Drop off the Wi-SUN PAN for ``duration_sec``, then rejoin.

        Distinct from ``simulate_reboot_window`` in the two ways that matter to
        a test. The node does not reboot: volatile properties, uptime and any
        in-flight OTA state survive, because losing the network link is not a
        power cycle. And on return it re-registers, because rejoining a PAN is
        exactly what makes firmware register unprompted — a reboot window's node
        never left the gateway's registry and so never re-announces.

        The window ends by deadline (see the ``online`` property) and the owed
        registration is flushed on the first request the node answers
        afterwards, so a test drives the whole cycle with ``advance_time`` /
        ``poll_through``.
        """
        self._online = False
        self._reboot_until = clock.epoch() + duration_sec
        self._rejoin_owed = True

    async def simulate_post_join_econnrefused(self, *, duration_sec: float = 120.0) -> None:
        """Rejoin the PAN, then refuse every connection for ``duration_sec``.

        The field shape this models is a node that comes back on the mesh and
        registers — so the gateway believes it is present and starts polling it
        — while its CoAP listener is not yet accepting. Every poll comes back
        ECONNREFUSED until the listener is up. That is a different signal from
        a node that is simply absent: the gateway's burst classifier and stuck-
        transport fast path both key on the ECONNREFUSED cause-chain, and
        neither fires for a plain timeout.

        The join half matters. Refusing connections without registering first
        is just ``simulate_port_closed``; it is the registration that puts the
        node back in the poll rotation and makes the refusals arrive.

        The window ends by deadline, checked when traffic is offered, so a test
        drives recovery with ``advance_time`` / ``poll_through``. No-op if no
        CoAP RPC is wired (standalone diagnostic mode).
        """
        await self.simulate_unsolicited_reregistration()
        if self.rpc is not None:
            close = getattr(self.rpc, "close_port", None)
            if close is not None:
                close(duration_sec=duration_sec)

    def get_state(self) -> NodeState:
        """Get current node state for control plane queries."""
        elapsed = _get_loop_time() - self._start_time
        return NodeState(
            device_id=self.device_id,
            node_type=self.node_type,
            online=self.online,
            uptime_seconds=int(elapsed),
            alarms_active=0,  # a node that alarms by rules reports its own
            alarms_rtn=self.alarms_rtn_persistent,
            firmware_main_cur=self.fw_main_cur,
            firmware_main_set=self.fw_main_set,
            firmware_main_pct=self.fw_main_pct,
            firmware_coproc_cur=self.fw_coproc_cur,
            firmware_coproc_set=self.fw_coproc_set,
            firmware_coproc_pct=self.fw_coproc_pct,
        )

    def _load_default_alarm_configs(self) -> None:  # noqa: B027 -- intentionally an opt-in hook, not abstract
        """Load alarm rules at construction. The base node evaluates none.

        A node that alarms by rules owns them itself: a pack's mock node runs
        the node's real rule code with its compiled-in rules. Kept as a hook
        so tests that build a node without rules can patch it by name.
        """

    def _mesh_rssi_jittered(self) -> int:
        """This node's signal strength now: its own baseline, plus a little drift.

        The drift is bounded so the value never crosses a ``classify_rssi``
        boundary (see ``_MESH_RSSI_BANDS``) — a node's link quality is a fact about
        the node, and a reviewer looking at the weak-links overlay or the per-node
        reliability rows should see the same fleet on the next poll.
        """
        drift = sim_rng.randint(-_MESH_RSSI_JITTER_DB, _MESH_RSSI_JITTER_DB)
        return self._mesh_rssi_baseline + drift

    def _generate_node_data(self) -> dict[str, Any]:
        """Generate simulated node feature set data."""
        data = create_feature_data(NODE_SET)

        current_time = _get_loop_time()
        uptime_seconds = int(current_time - self._start_time)

        data["do_id"] = self.id_mode
        data["ledA1"] = self.led_a1_state
        data["ledA2"] = self.led_a2_state
        data["ledB1"] = self.led_b1_state
        data["uptime"] = uptime_seconds
        data["sysTmp"] = round(sim_rng.uniform(25.0, 45.0), 1)
        data["fwMainCur"] = self.fw_main_cur
        data["fwMainSet"] = self.fw_main_set
        data["fwMainPct"] = self.fw_main_pct
        data["fwMainSta"] = self.fw_main_sta
        data["fwMainArm"] = self.fw_main_arm
        data["fwMainErr"] = self.fw_main_err
        data["fwCoprocCur"] = self.fw_coproc_cur
        data["fwCoprocSet"] = self.fw_coproc_set
        data["fwCoprocPct"] = self.fw_coproc_pct
        data["fwCoprocSta"] = self.fw_coproc_sta
        data["fwCoprocErr"] = self.fw_coproc_err
        data["meshRssi"] = self._mesh_rssi_jittered()

        # Time and location
        data["utcSync"] = True
        data["lat"] = self.lat
        data["lon"] = self.lon
        data["elevation"] = self.elevation
        data["coprocAnt"] = self.coproc_ant
        data["txPwrMain"] = self.tx_pwr_main
        data["txPwrCoproc"] = self.tx_pwr_coproc
        # A mock node never loses the gateway, so it never runs a fallback.
        data["txPwrFallback"] = 0
        data["commissioned"] = self.commissioned

        # Node-level alarms (NODE_ALM_LOWBATT at bit 0 when SoC < 20%)
        if self._sil_battery is not None and self._battery_soc < 20:
            data["alarm"] = 1  # ALARM_STATE_ALARM
            data["alarms_active"] = 1 << 0  # NODE_ALM_LOWBATT
        else:
            data["alarm"] = 0  # ALARM_STATE_NO_ALARM
            data["alarms_active"] = 0
        data["alarms_rtn"] = 0
        data["alarms_ack"] = 0

        return data

    def _generate_power_data(self) -> dict[str, Any]:
        """Generate power management feature set data.

        Models a generic rechargeable pack of about 25 V with a charging
        input. SoC comes from the firmware's own gauge (``battery_monitor``),
        fed the modelled battery current; vBat, iBat, tmpBat and vIn drift per
        poll and iIn is drawn fresh. The rest of the set keeps its initial
        values unless the node kind models its own charger
        (``_extend_power_data``). A node that measures no battery reports the
        set's initial values and batSoc = PWR_BATSOC_NOT_MEASURED, as an image
        without a battery monitor does.
        """
        if self._sil_battery is None:
            # Scalars boot at their init_value; an array's init_value is an
            # element fill, so arrays and byte strings keep the type default.
            data = {
                name: default if isinstance(default, list | bytes) else _prop_boot_value("pwr", name)
                for name, default in create_feature_data("pwr").items()
            }
            data["batSoc"] = BATTERY_SOC_NOT_MEASURED
            return data
        data = create_feature_data("pwr")

        # ── SoC: coulomb counting by the battery monitor ─────────────────────
        now = _get_loop_time()
        dt = now - self._last_power_poll_time
        self._last_power_poll_time = now

        self._sil_battery.tick(i_bat=self._battery_ibat, dt=max(dt, 0.0))
        if self._held_soc is not None:
            self._sil_battery.set_soc(self._held_soc)
        self._battery_soc = self._sil_battery.get_soc()
        data["batSoc"] = self._battery_soc

        # ── batSocSet: apply any pending operator override, then clear ────────
        # Firmware semantics: write 0-100 to override SoC; batSocSet reverts to
        # 0xFF (the "not set" sentinel from features.c:2322) on the next poll.
        if self._pending_bat_soc_set is not None:
            self._sil_battery.set_soc(self._pending_bat_soc_set)
            self._battery_soc = self._sil_battery.get_soc()
            data["batSoc"] = self._battery_soc
            self._pending_bat_soc_set = None
        data["batSocSet"] = 0xFF

        # ── Analog values: read current state → emit → drift for next poll ──────
        # Read FIRST so test-forced values are observed exactly as set, then
        # apply drift+clamp to the stored state ready for the following poll.
        if self._held_v_bat is not None:
            self._battery_vbat = self._held_v_bat
        data["vBat"] = self._battery_vbat
        self._battery_vbat = round(max(22.0, min(28.8, self._battery_vbat + sim_rng.uniform(-0.15, 0.15))), 2)

        data["iBat"] = self._battery_ibat
        self._battery_ibat = round(max(-0.5, min(2.5, self._battery_ibat + sim_rng.uniform(-0.2, 0.2))), 2)

        data["tmpBat"] = self._battery_tmp
        self._battery_tmp = round(max(15.0, min(45.0, self._battery_tmp + sim_rng.uniform(-0.3, 0.3))), 1)

        data["vIn"] = self._battery_vin
        self._battery_vin = round(max(30.0, min(44.0, self._battery_vin + sim_rng.uniform(-0.5, 0.5))), 2)

        data["iIn"] = round(sim_rng.uniform(0.5, 2.5), 2)

        self._extend_power_data(data)

        return data

    def _extend_power_data(self, data: dict[str, Any]) -> None:  # noqa: B027 -- intentionally an opt-in hook, not abstract
        """Add a node kind's own charger and power readings to a measured ``pwr`` poll.

        Called at the end of ``_generate_power_data`` for a node that measures
        its battery, after the battery readings are in ``data``; an override
        fills the rest of the set in place. The base node models no charger,
        so those properties keep their initial values.
        """

    def _configure_power(self, pwr_props: dict[str, Any]) -> None:  # noqa: B027 -- intentionally an opt-in hook, not abstract
        """Apply a desired-properties write to ``pwr`` beyond ``batSocSet``.

        A node kind that models its own charger or power settings overrides
        this to hold what it is written, so the write echoes back. The base
        node holds nothing else.
        """

    async def handle_advertisement(self, remote_addr: tuple[str, int], args: list[Any]) -> None:
        """Handle discovery advertisements from the gateway via UDP.

        ``args`` is ``[hash, utc_ms, status_word, window_s]`` or, from a gateway
        that sizes the spread to its mesh, ``[..., window_s, spread_s]``. As in
        firmware, items past the ones read are skipped, and the delay before
        registering is drawn from the spread when there is one (0 means none),
        bounded to 600 s.
        """
        if len(args) < 4:
            log.warning(f"[{self.device_id}] Invalid advertisement format")
            return

        adv_hash, _timestamp, mcast_status, resp_window = args[:4]
        if len(args) >= 5 and args[4]:
            resp_window = min(args[4], _REGISTRATION_SPREAD_BOUND_SEC)
        self.mcast_status = mcast_status

        if adv_hash != self.last_adv_hash:
            log.info(
                f"[{self.device_id}] Saw new UDP advertisement hash: {adv_hash[:8]} "
                f"from {remote_addr[0]}:{remote_addr[1]}"
            )
            self.last_adv_hash = adv_hash
            self._diff_snapshot.invalidate()
            if self._registration_pending:
                log.debug(f"[{self.device_id}] A registration is already pending; not queueing another")
                return
            self._registration_pending = True
            try:
                await self._register_after_delay(remote_addr, resp_window)
            finally:
                self._registration_pending = False

    async def _register_after_delay(self, remote_addr: tuple[str, int], window_s: float) -> None:
        """Wait a random delay inside ``window_s``, then send ``register`` to the advertising gateway."""
        # Simulated contention-avoidance backoff before registering. This is
        # *simulated* radio time, not real I/O, so it goes through the
        # injectable clock: under a TestClock it costs nothing, while a real
        # run still spreads registrations across the window.
        jitter = sim_rng.uniform(0.1, max(0.1, window_s))
        await clock.sleep(jitter)

        gw_addr = remote_addr[0]
        if gw_addr.startswith("fe80::"):
            gw_addr = f"{gw_addr}%{self.gateway_interface}"

        gw_uri = f"udp://[{gw_addr}]:{_GATEWAY_REGISTRATION_PORT}"
        log.info(f"[{self.device_id}] Registering with gateway at {gw_uri}")
        if self.udp_rpc is None:
            log.warning(f"[{self.device_id}] No UDP RPC available for registration")
            return
        try:
            await self.udp_rpc.send_rpc(gw_uri, "register", [self.device_id])
        except Exception:
            log.exception(f"[{self.device_id}] Failed to register")

    async def handle_get(self, _request: Any, args: list[Any]) -> dict[int, Any] | None:
        """Handle unified 'get' request to return all feature set data.

        ``args[0]`` (optional dict): desired properties (existing behavior).
        ``args[1]`` (optional dict): ondemand_targets ``{fkey: [pkey, ...]}`` — these
        properties are force-included in the diff regardless of deadband, mirroring
        firmware ``data_model.c:149-187``. See ``_decode_ondemand_targets``.
        """
        if not self.online:
            raise ConnectionError(f"[{self.device_id}] Node offline (rebooting)")

        await self._flush_owed_rejoin()

        log.info(f"[{self.device_id}] Received get request")

        # Process desired properties if present (args[0])
        if args and len(args) > 0 and isinstance(args[0], dict):
            desired = decode_message(args[0])
            log.info(f"[{self.device_id}] Received desired properties: {desired}")
            self._record_received_writes(desired)
            await self._process_desired_properties(desired)

        # Decode ondemand_targets if present (args[1])
        force_include: dict[str, set[str]] | None = None
        if len(args) >= 2 and isinstance(args[1], dict):
            force_include = _decode_ondemand_targets(args[1])
        elif len(args) >= 2 and args[1] is not None:
            log.warning(f"[{self.device_id}] Unexpected args[1] type {type(args[1]).__name__}; ignoring")

        # Simulated node response latency — clock-routed (see registration jitter).
        await clock.sleep(sim_rng.uniform(0.1, 0.5))
        self._tick_capabilities(1.0)

        full_response = self._stamp_feature_mask(self._generate_feature_data())
        full_response = self._apply_property_overrides(full_response)
        diff_response = self._diff_snapshot.compute_differential(full_response, force_include=force_include)
        response_int_keys = encode_message(diff_response)

        # Raw wire-level extras bypass the schema (and the diff snapshot, so
        # they ride along on every poll). handle_fget delegates here, so this
        # merge covers both verbs — for this class. A subclass that replaces
        # handle_get rather than extending it has to repeat the merge.
        for fkey, props in self._extra_wire_properties.items():
            response_int_keys.setdefault(fkey, {}).update(props)

        log.debug(f"[{self.device_id}] Responding with diff: {diff_response}")
        return response_int_keys

    async def _handle_get_verb(self, request: Any, args: list[Any]) -> dict[int, Any] | None:
        """Entry point for the ``get`` verb: acknowledge, then handle normally.

        The acknowledgement is read here rather than inside ``handle_get`` for
        one specific reason: ``handle_fget`` delegates to ``handle_get`` with
        the *same* args, so an ``args[2]`` parse in there would acknowledge on
        the fget path too. Real firmware does not — its dispatcher passes a
        null target mask for fget, and both the target and ack elements are
        gated on that mask being non-null, so an fget reads slot 0 and nothing
        else. A mock that acked on fget would clear its retention mask in a
        case the firmware does not, and the difference hides bugs rather than
        surfacing them: the mask would look correctly released in a test where
        real firmware would still be holding.

        Routing at the dispatcher keeps ``handle_get``'s signature untouched,
        which matters because several node types override it and two of them
        do not call ``super()``.
        """
        if len(args) >= 3:
            ack = args[2]
            # bool is a subclass of int; a boolean in the ack slot is a
            # malformed request, not sequence 0 or 1. Matches the gateway's
            # own strip_report_seq, which rejects bools for the same reason.
            seq = ack if isinstance(ack, int) and not isinstance(ack, bool) else None
            self.last_ack_received = seq
            if self._diff_snapshot.acknowledge(seq):
                self.ack_release_count += 1
        return await self.handle_get(request, args)

    async def handle_fget(self, request: Any, args: list[Any]) -> dict[int, Any] | None:
        """Handle 'fget' (full get) — return the complete feature set.

        Mirrors real firmware: invalidates the differential snapshot so the
        next compute_differential returns all properties, then delegates to
        handle_get for the full response + offline-guard + property processing.
        Deliberately does NOT go through _handle_get_verb — see its docstring.
        """
        self._diff_snapshot.invalidate()
        return await self.handle_get(request, args)

    def _tick_capabilities(self, dt_seconds: float = 1.0) -> None:
        """Advance per-node capability clocks (scanner aging, etc.).

        Subclasses with their own handle_get override should call this
        after their main 'advance time' work. The base handle_get calls
        it automatically after the asyncio.sleep placeholder."""
        if self._tag_scanner is not None:
            self._tag_scanner.tick(dt_seconds)

    def _process_tagctl_desired(self, props: dict[str, Any]) -> None:
        """Route tagctl RW_NV writes to the scanner. No-op if tag scanning is disabled."""
        if self._tag_scanner is not None:
            self._tag_scanner.process_desired(props)

    def configure_command_response(self, code: int, payload: bytes = b"") -> None:
        """Override the next ``cmd`` RPC with a non-success CoAP response.

        Stores a one-shot (code, payload) tuple. The next ``cmd`` RPC raises
        ``MockRpcError`` instead of echoing, so the in-memory bus surfaces
        the chosen code as a ``MeshNodeRpcError`` (4.xx -> HTTP 422, 5.xx
        -> HTTP 502) just as a real device would. Subsequent calls fall back
        to the default echo until ``configure_command_response`` is called
        again.

        Args:
            code: CoAP response code as an int (e.g. ``int(aiocoap.NOT_FOUND)``
                or the ``aiocoap.Code`` enum member directly — both work).
            payload: Optional response payload bytes (typically a short error
                detail surfaced in the HTTP problem response).
        """
        self._next_command_response = (int(code), payload)

    async def _handle_cmd_verb(self, request: Any, args: list[Any]) -> list[Any]:
        """Entry point for the ``cmd`` verb: the line's answer as one ``[seq, more, text]`` chunk.

        Firmware answers ``cmd`` in chunks the gateway pulls with ``cmore``
        (``firmware/docs/GatewayProtocol.md``); every mock answer fits in the
        first, so ``more`` is false and ``cmore`` is never asked. Kept apart
        from ``handle_cmd``, which returns the text alone, so a test that
        replaces ``handle_cmd`` still goes out in the reply's shape.
        """
        text = await self.handle_cmd(request, args)
        self._cli_seq += 1
        return [self._cli_seq, False, text]

    async def handle_cmd(self, _request: Any, args: list[Any]) -> str:
        """Handle firmware CLI 'cmd' RPC: `wisun name` as firmware answers it, anything else echoed.

        A secure node first refuses any line its build answers over USB only (secure_node.py).
        """
        if not self.online:
            raise ConnectionError(f"[{self.device_id}] Node offline")
        if self._next_command_response is not None:
            code, payload = self._next_command_response
            self._next_command_response = None
            raise MockRpcError(code, payload)
        command = args[0] if args else ""
        log.info(f"[{self.device_id}] CLI cmd: {command}")
        refused = secure_node.refusal(self, command)
        if refused is not None:
            return refused
        name_reply = self._wisun_name(command)
        if name_reply is not None:
            return name_reply
        return f"MOCK: {command}"

    def _wisun_name(self, command: str) -> str | None:
        """Answer `wisun name [new]` as firmware's cmd_wisun does; None for any other command.

        Firmware splits the line on whitespace, matches the verb ignoring
        case and the subcommand exactly, and stores only the first word after
        it, cut to 32 characters.
        """
        argv = command.split()
        if len(argv) < 2 or argv[0].lower() != "wisun" or argv[1] != "name":
            return None
        if len(argv) > 2:
            self.network_name = argv[2][:_NETWORK_NAME_MAX]
            return WISUN_NAME_SET_REPLY.format(name=self.network_name)
        return WISUN_NAME_GET_REPLY.format(name=self.network_name)

    async def handle_tst(self, _request: Any, _args: list[Any]) -> str:
        """Handle the firmware reachability ping verb.

        Mirrors the firmware's ``tst`` verb (``firmware/docs/GatewayProtocol.md``
        4.1), which returns a CBOR string ``"TST executed"`` on receipt. Firmware uses CoAP response code
        2.03 VALID; the mock CoAP infrastructure encodes non-None handler returns
        as 2.05 CONTENT (``src/mesh/coap_rpc.py:421``), which the gateway's
        ``send_rpc`` treats as success identically.

        Raises ``ConnectionError`` if the node is offline, matching the behaviour of
        ``handle_get`` and ``handle_cmd`` so offline-node test-harness paths are
        consistent across all verbs.
        """
        if not self.online:
            raise ConnectionError(f"[{self.device_id}] Node offline")
        return "TST executed"

    def _process_pack_desired_properties(self, desired: dict[str, Any]) -> None:  # noqa: B027 — intentional concrete no-op hook, not abstract
        """Template-method hook for the desired properties of a pack's own feature sets (no-op).

        A pack's node kinds override it to apply writes to the feature sets
        their pack defines. The generic base does nothing.
        """

    async def _process_desired_properties(self, desired: dict[str, Any]) -> None:  # noqa: C901
        """Process desired properties from gateway."""
        # Normalize incoming properties through the codec so FLOAT fields
        # (e.g. firmware-version floats `fwCoprocSet` / `fwMainSet`) are stored
        # float32-quantized. Mocks operate in float64 natively; without this,
        # a test that drives the mock directly via a Python dict will store a
        # value that real firmware could not represent, silently hiding
        # precision mismatches.
        desired = coerce_outbound_properties(desired)

        # A pack's node kinds apply writes to their own feature sets through
        # this hook; the generic base no-ops. Invoked before the generic
        # branches, so a pack's writes land first.
        self._process_pack_desired_properties(desired)

        if NODE_SET in desired:
            node_props = desired[NODE_SET]
            if "do_id" in node_props:
                self.id_mode = node_props["do_id"]
                log.info(f"[{self.device_id}] ID mode set to: {self.id_mode}")
            if "ledA1" in node_props:
                self.led_a1_state = node_props["ledA1"]
                log.info(f"[{self.device_id}] LED A1 set to: {self.led_a1_state}")
            if "ledA2" in node_props:
                self.led_a2_state = node_props["ledA2"]
                log.info(f"[{self.device_id}] LED A2 set to: {self.led_a2_state}")
            if "ledB1" in node_props:
                self.led_b1_state = node_props["ledB1"]
                log.info(f"[{self.device_id}] LED B1 set to: {self.led_b1_state}")

            # Location (RW_NV): apply the pushed position so the node reports it
            # back, letting node.lat/lon/elevation reach SYNCED instead of
            # drifting. Values are the raw decimicrodegree (lat/lon) / mm
            # (elevation) integers carried on the wire.
            if any(k in node_props for k in ("lat", "lon", "elevation")):
                self.lat = node_props.get("lat", self.lat)
                self.lon = node_props.get("lon", self.lon)
                self.elevation = node_props.get("elevation", self.elevation)
                log.info(f"[{self.device_id}] location set to: " f"lat={self.lat} lon={self.lon} elev={self.elevation}")

            # Coprocessor antenna select (RW_NV): apply and report back so the write
            # reaches SYNCED — mirrors real firmware, which persists
            # the selection and re-applies it on drift.
            if "coprocAnt" in node_props:
                self.coproc_ant = int(node_props["coprocAnt"])
                log.info(f"[{self.device_id}] coprocAnt set to: {self.coproc_ant}")

            # Transmit powers (RW_NV): stored and reported back, as the node does.
            if "txPwrMain" in node_props:
                self.tx_pwr_main = int(node_props["txPwrMain"])
            if "txPwrCoproc" in node_props:
                self.tx_pwr_coproc = int(node_props["txPwrCoproc"])

            if "commissioned" in node_props:
                self.commissioned = bool(node_props["commissioned"])
                log.info(f"[{self.device_id}] commissioned set to: {self.commissioned}")

            # Reboot scheduler — mirrors sys_mon.c:297-316: latch a positive
            # rebootTmo (consumed; second writes ignored while latched), go
            # dark after the countdown, then come back with reset uptime.
            if "rebootTmo" in node_props:
                tmo = node_props["rebootTmo"]
                if isinstance(tmo, int | float) and tmo > 0 and self._reboot_task is None:
                    log.info(f"[{self.device_id}] rebootTmo={tmo} latched; rebooting in {int(tmo)}s")
                    self._reboot_task = asyncio.create_task(self._run_reboot_lifecycle(int(tmo)))

            # Main-processor commit release (download-then-commit): apply the held/armed
            # image when the commit version matches — mirrors fw_slot_commit_if_armed.
            if "fwMainCmt" in node_props:
                cmt = float(node_props["fwMainCmt"])
                if cmt > 0.0 and self.fw_main_sta == 2 and abs(cmt - self.fw_main_arm) < 0.05:
                    self._start_main_commit()

            # The coprocessor MUST be processed before the main processor: the real device (tftp_mgr.c)
            # checks coproc first because a main-processor reboot would abort the coprocessor's DFU.
            if "fwCoprocSet" in node_props:
                target_version = node_props["fwCoprocSet"]
                if target_version <= 0.0:
                    # No goal, or a multicast enrollment for the coprocessor image (-v):
                    # stored and echoed, never a DFU (tftp_mgr acts only on
                    # fwCoprocSet > 0). The mock has no multicast receiver.
                    self.fw_coproc_set = target_version
                elif (
                    self.fw_coproc_cur != 0.0  # No DFU if the coprocessor never reported
                    and target_version != self.fw_coproc_cur
                    and self._ota_state == "idle"
                ):
                    self._start_firmware_update("coproc", target_version)

            if "fwMainSet" in node_props:
                target_version = node_props["fwMainSet"]
                if target_version <= 0.0:
                    # No goal, or a multicast enrollment (-v): stored and echoed,
                    # never a TFTP download (tftp_mgr acts only on fwMainSet > 0).
                    # The mock has no multicast receiver, so an enrolled node
                    # stays silent.
                    self.fw_main_set = target_version
                elif (
                    target_version != self.fw_main_cur
                    and self._ota_state == "idle"
                    # Already armed for this target: holding for commit,
                    # never re-download (mirrors tftp_mgr's fwMainArm gate).
                    and abs(self.fw_main_arm - target_version) >= 0.05
                    and not bad_core.refuses_goal(self, target_version)
                ):
                    self._start_firmware_update("main", target_version)

        if "tagctl" in desired:
            self._process_tagctl_desired(desired["tagctl"])

        if "pwr" in desired:
            pwr_props = desired["pwr"]

            # batSocSet override: stash for _generate_power_data to consume on next poll.
            # Firmware semantics: write 0-100 to re-anchor coulomb counter; writing 0xFF
            # is the "already applied" sentinel — no-op. Out-of-range values are ignored.
            if "batSocSet" in pwr_props:
                val = int(pwr_props["batSocSet"])
                if 0 <= val <= 100:
                    self._pending_bat_soc_set = val
                    log.info(f"[{self.device_id}] batSocSet override pending: {val}%")
                elif val == 0xFF:
                    pass  # operator clearing the sentinel — explicit no-op
                else:
                    log.warning(f"[{self.device_id}] batSocSet value {val} out of range [0,100] — ignored")

            self._configure_power(pwr_props)

    def _generate_feature_data(self) -> dict[str, Any]:
        """Generate feature set data. Override in subclasses."""
        return {
            NODE_SET: self._generate_node_data(),
            "pwr": self._generate_power_data(),
        }

    def _stamp_feature_mask(self, feature_data: dict[str, Any]) -> dict[str, Any]:
        """Declare which feature sets this node runs, as real firmware does.

        Firmware publishes ``node.featSets``, the keys of its compiled-in
        feature sets, and ``node.featureMask``, their bits at the live
        positions; the gateway reads the sets from ``featSets`` to classify the
        device and to prune config that belongs to a role the device has
        dropped, and the stored mask types the node at the next boot.

        Derived from the feature sets this node actually emits rather than
        hard-coded per node type, so a subclass that adds or drops a feature
        set cannot silently disagree with its own declaration.
        """
        node_props = feature_data.get(NODE_SET)
        # ``create_feature_data`` pre-fills every schema key, so featureMask is
        # already present as 0 -- the "uninitialized" value the gateway treats
        # as not authoritative. Only a nonzero mask is a deliberate declaration
        # (a test pinning a specific role), and that one is left alone.
        if not isinstance(node_props, dict) or node_props.get("featureMask"):
            return feature_data

        registry = get_registry()
        live_mask = registry.always_on_mask()
        keys: list[int] = []
        for name in feature_data:
            try:
                key = registry.get_feature_key(name)
            except KeyError:  # a set the schema does not know is not declarable
                continue
            keys.append(key)
            if name in registry.positions:
                live_mask |= registry.feature_bit(name)

        node_props["featSets"] = sorted(keys)
        node_props["featureMask"] = live_mask
        return feature_data

    def _apply_property_overrides(self, feature_data: dict[str, Any]) -> dict[str, Any]:
        """Merge test-injected property overrides on top of generated feature data.

        Called after _generate_feature_data() and before compute_differential().
        Supports scalar overrides and sparse array overrides (for tmpdata channels).
        """
        for fs_name, overrides in self._property_overrides.items():
            if fs_name not in feature_data:
                continue
            for prop, value in overrides.items():
                if prop == "_array_overrides":
                    # Sparse array override: {"field": "tmpdata", "entries": {0: 95.0, 2: 80.0}}
                    arr = feature_data[fs_name].get(value["field"], [])
                    for idx, val in value["entries"].items():
                        if idx < len(arr):
                            arr[idx] = val
                    feature_data[fs_name][value["field"]] = arr
                else:
                    feature_data[fs_name][prop] = value
        # Route the merged data through the codec so test-injected FLOAT
        # overrides are float32-quantized before being reported. Without this
        # wrap, isolated mock tests silently pass values (e.g. 2.1) that real
        # firmware cannot represent — the device would report 2.09999990463...
        return coerce_outbound_properties(feature_data)

    def _start_firmware_update(self, processor: str, target_version: float) -> None:
        """Initiate an OTA firmware update."""
        if self._ota_state != "idle":
            log.warning(f"[{self.device_id}] OTA update already in progress")
            return

        current_time = _get_loop_time()
        if current_time < self._ota_cooldown_until:
            remaining = self._ota_cooldown_until - current_time
            log.info(f"[{self.device_id}] OTA holdoff active, scheduling re-check in {remaining:.1f}s")
            # The goal is in the data model already, as on a real node, so the
            # re-check below finds it; without this a goal that lands in the
            # holdoff is lost until the gateway writes it again.
            if processor == "main":
                self.fw_main_set = target_version
            else:
                self.fw_coproc_set = target_version
            loop = asyncio.get_running_loop()
            loop.call_later(remaining + 0.1, self._check_pending_ota)
            return

        self._ota_processor = processor
        self._ota_state = "downloading"

        # fw*set mirrors the gateway's desired-prop write landing in the data
        # model (a gateway write, not a firmware one); sta/pct/err are the
        # firmware's own report, matching real init_transfer.
        if processor == "main":
            self.fw_main_set = target_version
            self.fw_main_pct = 1
            self.fw_main_sta = 1  # DOWNLOADING
            self.fw_main_err = 0
        else:
            self.fw_coproc_set = target_version
            self.fw_coproc_pct = 1
            self.fw_coproc_sta = 1  # DOWNLOADING
            self.fw_coproc_err = 0

        log.info(f"[{self.device_id}] Starting OTA update for {processor} to {target_version}")
        self._ota_task = asyncio.create_task(self._run_ota_lifecycle(target_version))

    def _check_pending_ota(self) -> None:
        """Re-check stored properties for pending OTA after holdoff expires.

        Mirrors real firmware tftp_mgr_process() periodic re-check behavior.
        The coprocessor is checked before the main processor (matches real firmware priority).
        """
        if self._ota_state != "idle":
            return
        # Coprocessor before main processor (matches real firmware priority)
        if (
            self.fw_coproc_set != 0.0
            and self.fw_coproc_cur != 0.0  # no DFU if the coprocessor never reported
            and self.fw_coproc_set != self.fw_coproc_cur
        ):
            self._start_firmware_update("coproc", self.fw_coproc_set)
            return
        if (
            self.fw_main_set > 0.0
            and self.fw_main_set != self.fw_main_cur
            and abs(self.fw_main_arm - self.fw_main_set) >= 0.05  # armed → holding, no re-download
        ):
            self._start_firmware_update("main", self.fw_main_set)

    async def _run_ota_lifecycle(self, target_version: float) -> None:
        """Run the OTA update lifecycle matching real device behavior.

        State-reporting firmware: the node reports through fwMainSta/fwCoprocSta and
        never writes the fw*set goals.

        Main-processor sequence (download-then-commit):
        1. TFTP download: fwMainSta=DOWNLOADING, fwMainPct 1->99
        2. Verified + armed: fwMainPct=100, fwMainArm=target, fwMainSta=ARMED
        3. Hold (no reboot) until the gateway writes a matching fwMainCmt —
           see _process_desired_properties / _run_main_commit_lifecycle.

        Coprocessor sequence (DFU, node stays online):
        1. TFTP download: fwCoprocSta=DOWNLOADING, fwCoprocPct 1->99
        2. DFU applied: fwCoprocPct=100, fwCoprocSta=COMMITTING (coprocessor rebooting)
        3. Coprocessor back on the new app: fwCoprocCur=target, fwCoprocSta=IDLE
        """
        processor = self._ota_processor

        try:
            # Downloading (progress 1->99) — same for both processors
            self._ota_state = "downloading"
            download_steps = 20
            step_delay = self.ota_download_duration / download_steps

            for i in range(download_steps):
                await clock.sleep(step_delay)
                progress = max(1, min(99, int((i + 1) / download_steps * 99)))
                self._set_progress(processor, progress)

            if processor == "main":
                # Verified + armed: hold for commit, no reboot.
                self.fw_main_pct = 100
                self.fw_main_arm = target_version
                self.fw_main_sta = 2  # ARMED
                log.info(f"[{self.device_id}] OTA main armed (v{target_version}) — holding for commit")
            else:
                # DFU applied; the coprocessor reboots into the new app while the
                # node (main processor) stays online, then coproc_core reports the version.
                self.fw_coproc_pct = 100
                self.fw_coproc_sta = 3  # COMMITTING
                await clock.sleep(self.ota_reboot_duration)
                self.fw_coproc_cur = target_version
                self.fw_coproc_sta = 0  # IDLE — goal met
                log.info(f"[{self.device_id}] OTA coproc complete. Version: {target_version}")

            self._ota_state = "idle"
            self._ota_processor = None
            self._ota_cooldown_until = _get_loop_time() + self.OTA_HOLDOFF_SECONDS

        except asyncio.CancelledError:
            log.warning(f"[{self.device_id}] OTA update cancelled")
            self._ota_state = "idle"
            self._ota_processor = None
            if processor == "main":
                self.fw_main_pct = 0
                self.fw_main_sta = 0
            else:
                self.fw_coproc_pct = 0
                self.fw_coproc_sta = 0
            self._ota_cooldown_until = _get_loop_time() + self.OTA_HOLDOFF_SECONDS
            raise

    def _start_main_commit(self) -> None:
        """Begin applying the held/armed main image (gateway commit accepted)."""
        if self._main_commit_task is not None and not self._main_commit_task.done():
            return
        self.fw_main_sta = 3  # COMMITTING
        self._main_commit_task = asyncio.create_task(self._run_main_commit_lifecycle())

    async def _run_main_commit_lifecycle(self) -> None:
        """Apply the armed image: reboot offline, come back on the new version."""
        target = self.fw_main_arm
        log.info(f"[{self.device_id}] main commit accepted (v{target}) — applying")
        await clock.sleep(0.2)  # COMMITTING visible briefly before the reboot
        self._online = False
        await clock.sleep(self.ota_reboot_duration)
        if await bad_core.run_trial(self, target):
            return
        self.fw_main_cur = target
        self.fw_main_arm = 0.0
        self.fw_main_pct = 0
        self.fw_main_sta = 0  # IDLE — fresh boot on the new version
        self._start_time = _get_loop_time()
        self._online = True
        self._diff_snapshot.invalidate()
        log.info(f"[{self.device_id}] OTA main complete. Version: {target}")

    async def _run_reboot_lifecycle(self, countdown_sec: int) -> None:
        """Mirror firmware remote reboot: countdown → offline → uptime reset → online.

        Re-registration is driven by the next gateway advertisement (the test
        calls harness.advertise()) or by NodeHandle.simulate_udp_register(),
        matching the real boot → advert → register flow (net_mon.c:520-665).
        """
        try:
            await clock.sleep(countdown_sec)
            self._online = False
            log.info(f"[{self.device_id}] rebooting (offline)...")
            await clock.sleep(self.reboot_offline_duration)
            # The honest power cycle: volatile props to boot values, NV kept,
            # uptime reset (reboot() sees itself as the current task and does
            # not self-cancel).
            self.reboot()
            self._online = True
            log.info(f"[{self.device_id}] reboot complete (awaiting advert to re-register)")
        except asyncio.CancelledError:
            # cancel_pending_reboot cancels with the task still attached:
            # the node dies instead of rebooting. A power-
            # cycle reboot() detaches the task first, so it skips this.
            if self._reboot_task is not None:
                self._online = False
            raise
        finally:
            self._reboot_task = None

    def _set_progress(self, processor: str | None, percent: int) -> None:
        """Update firmware update progress."""
        if processor == "main":
            self.fw_main_pct = percent
        else:
            self.fw_coproc_pct = percent
        log.debug(f"[{self.device_id}] OTA {processor} progress: {percent}%")

    async def shutdown(self) -> None:
        """Shutdown the node gracefully."""
        if self._ota_task and not self._ota_task.done():
            self._ota_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._ota_task
        if self._main_commit_task and not self._main_commit_task.done():
            self._main_commit_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._main_commit_task
        log.info(f"[{self.device_id}] Shutdown complete")
