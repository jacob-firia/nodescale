# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""High-level device verb interface wrapping a MockNode for E2E tests.

Provides simple methods to control mock node state. Changes take effect
on the next harness.poll(). All verbs are synchronous unless noted.

The fixtures' lifecycle stays in conftest.py; the verbs live here.

The verbs here are the ones every node has. A product whose packs add node
kinds subclasses ``NodeHandle`` with their verbs and names the subclass in
``E2EHarness.node_handle_class``.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING, Any, ClassVar

if TYPE_CHECKING:
    from src.simulation.mock.core.base_node import MockNode

# The summary state an alarm-carrying feature set reports in its ``alarm``
# property, beside its ``alarms_active`` and ``alarms_rtn`` masks.
ALARM_STATE_NO_ALARM = 0
ALARM_STATE_ALARM = 1
ALARM_STATE_RTN = 3


class NodeHandle:
    """High-level device verb interface wrapping a MockNode.

    Provides simple methods to control mock node state. Changes take
    effect on the next harness.poll(). All verbs are synchronous.

    The raw set() escape hatch accepts any property name from features_desc.py.
    See src/mesh/features_desc.py for the full list of feature sets and properties.
    """

    #: Feature sets whose ``alarms_trip`` mask latches each alarm that trips,
    #: so ``set_alarm`` sets the bit there too. None of the core's sets does.
    trip_latching_sets: ClassVar[frozenset[str]] = frozenset()

    def __init__(self, mock_node: MockNode) -> None:
        self._node = mock_node
        self._alarm_active: dict[str, int] = {}
        self._alarm_rtn: dict[str, int] = {}
        self._alarm_trip: dict[str, int] = {}

    # --- Identity ---

    @property
    def device_id(self) -> str:
        """The mock node's hardware identifier (e.g. ``tst_node-1``)."""
        return self._node.device_id

    # --- Connectivity ---

    def online(self) -> None:
        """Make the node respond to poll requests."""
        self._node.online = True

    def offline(self) -> None:
        """Make the node stop responding (gateway marks offline after MAX_FAILED_POLLS)."""
        self._node.online = False

    async def go_dark(self) -> None:
        """Take the node permanently offline (does not re-register). For use in tests
        that verify expected-down window expiry without rejoin."""
        self.offline()

    async def simulate_udp_register(self) -> None:
        """Send a fresh UDP register RPC to the gateway, from this node's own address.

        The real wire form (``["register", [device_id]]``), delivered through the
        in-memory bus to the gateway's registration handler. The source address
        is the node's own bind: registration is the authority for a node's
        address, so any other one re-points the gateway at an endpoint nobody
        listens on (see ``simulate_unsolicited_reregistration``).
        """
        await self._node.simulate_unsolicited_reregistration()

    async def simulate_reboot_window(self, *, duration_seconds: int = 30) -> None:
        """Take the node offline immediately and schedule a re-online after duration_seconds.

        Returns immediately — the re-online happens in a background task so the
        caller can make assertions during the offline window without sleeping.

        Used by reboot-intent E2E tests to simulate the firmware reboot + rejoin
        cycle without waiting for the full window.
        """
        self.offline()

        async def _restore_online_after_delay() -> None:
            await asyncio.sleep(duration_seconds)
            self.online()

        asyncio.ensure_future(_restore_online_after_delay())  # noqa: RUF006

    def reboot(self) -> None:
        """Power-cycle the node NOW — the honest firmware reboot.

        Non-NV writable props return to their features_desc boot values, NV
        props survive, ``node.uptime`` restarts, any latched ``rebootTmo``
        countdown dies with the old boot. Unlike ``reset``, this restores
        nothing to scenario seeds and keeps test instrumentation (received-
        writes ledger, property overrides) intact. Connectivity is untouched;
        compose with ``offline()``/``online()`` for a dark window.
        """
        self._node.reboot()

    async def cancel_pending_reboot(self) -> None:
        """Cancel a latched mock reboot so the node never reboots or rejoins.

        For expiry-without-rejoin tests: pairs a delivered rebootTmo with a
        node that dies instead of rebooting. Awaits the
        cancelled task so the node is deterministically offline on return.
        """
        task = self._node._reboot_task
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def simulate_port_closed(self) -> None:
        """Simulate a closed CoAP port — every poll raises ECONNREFUSED.

        Drives the stuck-transport fast path that schedules a context
        reset on the gateway. See ``MockNode.simulate_port_closed`` for
        the underlying mechanism (sets a flag on the in-memory MockCoAPRPC
        endpoint so the bus raises ``aiocoap.error.NetworkError`` whose
        ``__cause__`` is ``OSError(ECONNREFUSED)`` — the same shape real
        aiocoap produces when ICMPv6 Port Unreachable returns).
        """
        await self._node.simulate_port_closed()

    def simulate_response_loss(self, count: int = 1) -> None:
        """Lose the next ``count`` poll responses AFTER the node processes them.

        The node applies desired properties and advances its differential
        snapshot, but the gateway's RPC times out — the lost-diff-response
        failure mode the verify-freshness check covers.

        Under the diff acknowledgement the content the lost response carried
        stays in the node's retention mask and rides the next response, so the
        loss self-corrects.
        """
        self._node.simulate_response_loss(count)

    def simulate_link_quality(
        self,
        *,
        loss_rate: float = 0.0,
        delay_range: tuple[float, float] | None = None,
    ) -> None:
        """Give this node a lossy and/or slow link, for as long as it stands.

        ``loss_rate=0.1`` loses roughly one response in ten;
        ``delay_range=(0.2, 2.0)`` adds 200 ms-2 s of transit per RPC. Both
        draw from the seeded simulation generator, so a failure reproduces.

        Use it to assert the gateway still converges over a bad link rather
        than only over a perfect one::

            h.node(device_id).simulate_link_quality(loss_rate=0.2)
            for _ in range(10):
                await h.poll()

        Call with no arguments to restore a perfect wire.
        """
        self._node.simulate_link_quality(loss_rate=loss_rate, delay_range=delay_range)

    async def simulate_silent_write_drop(self, dotted: str) -> None:
        """``configure_silent_drop`` addressed by one dotted "featureSet.prop"."""
        await self._node.simulate_silent_write_drop(dotted)

    @property
    def ack_release_count(self) -> int:
        """How many gateway echoes have actually released the retention mask.

        Zero after a converged write means the convergence came from somewhere
        other than the ack loop — the assertion that separates a real pass from
        a test that would also pass on unpatched code.
        """
        return self._node.ack_release_count

    @property
    def last_ack_received(self) -> int | None:
        """The sequence the gateway last echoed, or None for the null sentinel."""
        return self._node.last_ack_received

    @property
    def report_seq(self) -> int:
        """The sequence this node stamped into its most recent response."""
        return self._node._diff_snapshot.report_seq

    @property
    def unacked(self) -> dict[str, set[str]]:
        """Properties the node is still holding for re-delivery."""
        return self._node._diff_snapshot.unacked

    async def simulate_unreachable(self) -> None:
        """Simulate a transient mesh transport failure — bare NetworkError.

        Drives the transport-error path: ``MeshService.send_command`` catches
        ``aiocoap.error.NetworkError`` and translates it to
        ``MeshTransportError``, which the API layer maps to HTTP 502.

        Distinct from ``simulate_port_closed`` (which carries an
        ``OSError(ECONNREFUSED)`` cause-chain that the stuck-transport
        fast path keys off of). This path raises a bare NetworkError —
        the shape aiocoap produces for DNS failures, "host unreachable",
        and other transient transport hiccups.
        """
        await self._node.simulate_unreachable()

    # --- CoAP response injection ---

    def configure_command_response(self, code: Any, payload: bytes = b"") -> None:
        """Override the next ``cmd`` RPC with a non-success CoAP response.

        Routes through ``MockNode.configure_command_response`` so the next
        ``POST /api/v1/nodes/<id>/cmd`` returns a domain-mapped HTTP
        error (4.xx -> 422, 5.xx -> 502) instead of the default echo.

        Accepts an int or an ``aiocoap.Code`` enum member; both are
        coerced to the wire-int form on the way down.
        """
        self._node.configure_command_response(int(code), payload)

    # --- Raw escape hatch ---

    def received_writes(self) -> list[dict[str, Any]]:
        """Desired-property writes this node has received, in arrival order.

        Each entry: ``{"feature_set", "property", "value", "ts"}``. This is
        the node-side ledger — drive↔observe symmetry for write-path tests:
        assert what the "firmware" actually received (including the negative,
        e.g. "no CoAP write carried do_id") without trusting the gateway
        twin's own bookkeeping. Cleared by ``resetAll()`` / the reset verb.
        """
        return self._node.received_writes

    def clear_received_writes(self) -> None:
        """Empty the received-writes ledger for this node."""
        self._node.clear_received_writes()

    def set(self, feature_set: str, prop: str, value: Any) -> None:
        """Set any feature set property override. Takes effect on next poll.

        Args:
            feature_set: Feature set name (e.g., "envsns", "pwr")
            prop: Property name from features_desc.py (e.g., "batSoc")
            value: Property value (must match expected type)
        """
        if feature_set not in self._node._property_overrides:
            self._node._property_overrides[feature_set] = {}
        self._node._property_overrides[feature_set][prop] = value

    def hold_still(self) -> None:
        """Report the same values on every later poll.

        Pins each property the node reports at its current value: radio
        signal jitter, battery and sensor noise, a reading still settling,
        uptime. A poll sweep after this changes nothing the gateway can see,
        which is what a test needs to tell work done because data changed
        from work done merely because a poll happened.

        A property already overridden keeps its override, and a later
        ``set()`` (or any verb built on it, such as ``set_battery_soc``) still wins.
        """
        overrides = self._node._property_overrides
        for feature_set, props in self._node._generate_feature_data().items():
            if not isinstance(props, dict):
                continue
            pinned = overrides.setdefault(feature_set, {})
            for prop, value in props.items():
                pinned.setdefault(prop, value)

    def inject_wire_property(self, feature_key: int, prop_key: int, value: Any) -> None:
        """Emit a raw int-keyed property the schema doesn't know about.

        Merged into every get/fget response AFTER schema encoding, bypassing
        features_desc.py entirely — simulates a node whose firmware emits a
        property key this gateway doesn't recognize (newer firmware adding a
        property, or stale firmware emitting a since-retired key). The
        gateway must skip the key, ingest the rest of the feature set, and
        record a ``schema_mismatch`` error. Takes effect on the next poll.

        Args:
            feature_key: Feature set integer key (e.g. 1 for node).
            prop_key: Property integer key NOT present in features_desc.py.
            value: Any CBOR-encodable value.
        """
        self._node._extra_wire_properties.setdefault(feature_key, {})[prop_key] = value

    def configure_silent_drop(self, feature_set: str, prop: str) -> None:
        """Configure the mock node to silently ignore writes for a property.

        The node will continue to ACK CoAP writes (returning 2.05 Changed) but
        will NOT update its reported value — simulating firmware-side silent write
        drops, which the gateway's drift enforcement (its desired value wins) has to
        catch.

        Implemented by locking ``_property_overrides[feature_set][prop]`` to the
        node's current reported value for that property.  ``_apply_property_overrides``
        runs after ``_generate_feature_data`` on every poll, so the override wins
        even if the mock's internal state is updated by ``_process_desired_properties``.

        Takes effect on the next poll cycle.

        To restore normal behaviour, call ``node.set(feature_set, prop, new_value)``
        with the correct firmware-applied value, or clear the override manually.

        Args:
            feature_set: Feature set name (e.g. ``"pwr"``).
            prop: Property name (e.g. ``"batSocSet"``).
        """
        # Capture the current value from the node's generated feature data.
        # Fall back to 0 for unknown properties.
        try:
            current_data = self._node._generate_feature_data()
            current_value = current_data.get(feature_set, {}).get(prop, 0)
        except Exception:  # pragma: no cover  # noqa: BLE001
            current_value = 0
        # Freeze it via the property override mechanism.
        self.set(feature_set, prop, current_value)

    # --- Alarm verbs ---

    def set_alarm(self, bit: int, *, active: bool = True, feature_set: str) -> None:
        """Set or clear an alarm bit.

        Args:
            bit: Alarm ID (bit position in bitmask)
            active: True to activate, False to deactivate
            feature_set: The alarm-carrying feature set the bit belongs to
        """
        mask = self._alarm_active.get(feature_set, 0)
        if active:
            mask |= 1 << bit
        else:
            mask &= ~(1 << bit)
        self._alarm_active[feature_set] = mask

        self.set(feature_set, "alarms_active", mask)
        self.set(feature_set, "alarm", ALARM_STATE_ALARM if mask else ALARM_STATE_NO_ALARM)

        if feature_set in self.trip_latching_sets and active:
            trip = self._alarm_trip.get(feature_set, 0)
            trip |= 1 << bit
            self._alarm_trip[feature_set] = trip
            self.set(feature_set, "alarms_trip", trip)

    def clear_alarm(self, bit: int, feature_set: str) -> None:
        """Clear an alarm and set return-to-normal.

        Args:
            bit: Alarm ID (bit position in bitmask)
            feature_set: The alarm-carrying feature set the bit belongs to
        """
        self.set_alarm(bit, active=False, feature_set=feature_set)

        rtn = self._alarm_rtn.get(feature_set, 0)
        rtn |= 1 << bit
        self._alarm_rtn[feature_set] = rtn
        self.set(feature_set, "alarms_rtn", rtn)

        active_mask = self._alarm_active.get(feature_set, 0)
        if active_mask == 0:
            self.set(feature_set, "alarm", ALARM_STATE_RTN)

    # --- Environmental-sensor verbs ---

    def set_env_reading(self, *, air_temp: float | None = None, humidity: float | None = None) -> None:
        """Move an envsensor node's readings; its threshold alarms follow on the next poll."""
        self._node.set_reading(air_temp=air_temp, humidity=humidity)

    # --- Power verbs ---

    def set_battery_soc(self, pct: int) -> None:
        """Override battery state of charge.

        Args:
            pct: Battery SoC percentage (0-100)
        """
        self.set("pwr", "batSoc", pct)

    def set_power(self, *, v_bat: float, i_bat: float) -> None:
        """Override battery voltage and current.

        Args:
            v_bat: Battery voltage in volts
            i_bat: Battery current in amps (positive = charging)
        """
        self.set("pwr", "vBat", v_bat)
        self.set("pwr", "iBat", i_bat)
