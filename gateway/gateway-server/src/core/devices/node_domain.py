# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Nodes feature — domain types.

Node (business-layer device representation), NodeRegistry
(collection indexed by MAC), and ConnectivityState. No I/O.

Node replaces the ephemeral DeviceRecord + FeatureSetData Store records
with a single mutable object that accumulates poll data over time.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from src.core.devices.entities.expected_down import ExpectedDownCause, ExpectedDownStatus
from src.core.devices.feature_dialects import decode_enabled_sets
from src.core.devices.rules.device_classification import motion_sources
from src.core.devices.rules.device_type_helpers import derive_device_type
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

log = logging.getLogger(__name__)


@dataclass
class ConnectivityState:
    """Transport-level connectivity snapshot for a device.

    Mutable — updated on each poll cycle by the ingestion adapter.
    """

    status: str = "unknown"  # "online" | "offline" | "unknown"
    poll_count: int = 0
    response_count: int = 0
    failed_polls: int = 0
    last_seen: float | None = None
    uri: str | None = None
    registered_at: float = 0.0
    # Poll schedule: the freshness widget colours on missed polls and
    # counts down to the next one, so both the miss budget and the due time
    # travel with the snapshot rather than being re-derived per reader.
    max_failed_polls: int = 3
    next_poll_at: float | None = None
    poll_interval_sec: float | None = None
    # The radio whose mesh the node is on; None until the transport has said.
    mesh: str | None = None
    # The MAC of the radio the node is reached through on that mesh (its link,
    # src/mesh/device_links.py): its device id, except on Thread.
    link_mac: str | None = None
    # Registrations the transport handled for this device since its twin was
    # created (a restart starts the count again), the repeats among them (no answer came between them), and the
    # epoch of the latest. Repeats climbing while response_count stands still
    # is a node the gateway hears but cannot reach.
    registrations_received: int = 0
    registrations_repeated: int = 0
    last_registration_at: float | None = None


@dataclass(frozen=True, slots=True)
class MotionObservation:
    """How far the reported motion value moved between the last two applied polls.

    The value is the property a device kind names as its motion source
    (``DeviceKind.motion_source``), in that property's own units. Firmware may
    report such a value only when it changed by more than a deadband since the
    last report, and send no "moving" property at all, so the motion signal is
    the change in the accumulated value from one applied poll to the next. The
    aggregate refreshes this once per applied poll (``Node.observe_motion``):

    - ``delta_deg`` is ``None`` until two polls have been applied with a
      value (no baseline), and ``0.0`` for a poll that carried no new value —
      deadband suppression means "unchanged", not "unknown";
    - ``observed_at`` is the ``last_seen`` stamp of the poll that produced it.
    """

    prev_cur_ang: float | None
    cur_ang: float | None
    delta_deg: float | None
    observed_at: float | None


_NO_MOTION = MotionObservation(prev_cur_ang=None, cur_ang=None, delta_deg=None, observed_at=None)


class Node:
    """Business-layer representation of a mesh device.

    Holds connectivity state and accumulated feature set data.
    Indexed by device_id (MAC address) in the NodeRegistry.

    This is NOT the transport-layer TransportNodeProxy (which lives in mesh/
    and handles CBOR encoding, CoAP URIs, poll semaphores). Node is the
    business-layer view that features and routes read from.
    """

    __slots__ = (
        "_connectivity",
        "_device_id",
        "_expected_down",
        "_feature_data",
        "_feature_set_names",
        "_has_been_confirmed",  # rejoin signal
        "_motion",
        "_needs_reclassification",
        "_reported_at",
    )

    def __init__(self, device_id: str) -> None:
        self._device_id = device_id
        self._connectivity = ConnectivityState()
        self._feature_data: dict[str, dict[str, Any]] = {}
        # When each property was last carried on the wire, mirroring the
        # shape of _feature_data. Under deadband suppression a value that has
        # not moved is not re-sent, so this is "the last poll whose answer
        # held this value" — which is exactly the age a frozen reading needs.
        self._reported_at: dict[str, dict[str, float]] = {}
        self._feature_set_names: set[str] = set()
        # Set by mark_for_reclassification() (called from the mesh-layer
        # registration observer). The first merge_feature_data after the
        # flag is raised REPLACES the accumulator instead of appending —
        # so the post-merge set reflects only what the device just reported,
        # not the union of everything it has ever reported. The flag is
        # single-shot; subsequent merges in the same poll cycle accumulate
        # normally so multi-feature polls land coherently.
        self._needs_reclassification: bool = False
        self._expected_down: ExpectedDownStatus | None = None
        self._has_been_confirmed: bool = False
        self._motion: MotionObservation = _NO_MOTION

    @property
    def device_id(self) -> str:
        return self._device_id

    @property
    def connectivity(self) -> ConnectivityState:
        return self._connectivity

    @property
    def is_online(self) -> bool:
        return self._connectivity.status == "online"

    @property
    def feature_set_names(self) -> list[str]:
        """Sorted list of feature set names seen from this device."""
        return sorted(self._feature_set_names)

    @property
    def device_type(self) -> str | None:
        """Derived role, preferring the device's wire declaration over the accumulator.

        Role is derived from the device's authoritative declaration of which
        feature sets it is currently running, decoded via the declaration
        precedence (``feature_dialects.decode_enabled_sets``): a pinned
        ``node.featSets`` array, else the key-presence accumulator. This lets a
        freshly-booted device be classified immediately on first ``node`` poll
        — before its discriminator feature sets have been polled — and lets a
        live declaration outvote stale residue still sitting in the
        accumulator from a prior flash image.

        In every other case (no node yet polled, no declaration, a declaration
        that decodes to empty because only unknown keys were set) it falls
        through to the key-presence set.

        Hierarchy and rationale: see
        ``src/core/devices/rules/device_type_helpers.py``.
        """
        node_props = self._feature_data.get(NODE_SET)
        pack = (self._feature_data.get("app") or {}).get("pack") or None
        names = decode_enabled_sets(node_props, self._feature_set_names, pack)
        return derive_device_type(names)

    # -- Mutations (called by ingestion flow) ---------------------------------

    def update_connectivity(
        self,
        *,
        status: str,
        poll_count: int,
        response_count: int,
        failed_polls: int,
        last_seen: float | None,
        uri: str | None,
        registered_at: float = 0.0,
        max_failed_polls: int = 3,
        next_poll_at: float | None = None,
        poll_interval_sec: float | None = None,
        mesh: str | None = None,
        link_mac: str | None = None,
        registrations_received: int = 0,
        registrations_repeated: int = 0,
        last_registration_at: float | None = None,
    ) -> None:
        """Update connectivity state from a poll result.

        ``registered_at`` is the epoch of first mesh discovery; 0.0 means
        "unknown" and never clobbers a previously known value.

        ``max_failed_polls`` / ``next_poll_at`` / ``poll_interval_sec`` are the
        poll schedule as the transport saw it on this attempt, ``mesh`` the
        radio whose mesh polled it and ``link_mac`` the radio's MAC there.
        """
        c = self._connectivity
        c.status = status
        c.poll_count = poll_count
        c.response_count = response_count
        c.failed_polls = failed_polls
        c.last_seen = last_seen
        c.uri = uri
        c.max_failed_polls = max_failed_polls
        c.next_poll_at = next_poll_at
        c.poll_interval_sec = poll_interval_sec
        c.registrations_received = registrations_received
        c.registrations_repeated = registrations_repeated
        c.last_registration_at = last_registration_at
        if mesh is not None:
            c.mesh = mesh
        if link_mac is not None:
            c.link_mac = link_mac
        if registered_at:
            c.registered_at = registered_at

    def mark_for_reclassification(self) -> None:
        """Signal that the next poll's feature set is authoritative.

        Called by the mesh-layer registration observer when a device
        re-registers. The next ``merge_feature_data`` call REPLACES the
        accumulator (single-shot), then subsequent merges in the same poll
        cycle accumulate normally. After the replacement, sub-aggregates are
        reconciled in ``DeviceRegistry.ingest`` so role-specific objects
        whose features have disappeared are torn down.
        """
        self._needs_reclassification = True

    @property
    def needs_full_get(self) -> bool:
        """True when the next CoAP poll must be a full fget, not a differential get.

        Set by mark_for_reclassification(). merge_feature_data clears it
        automatically after the accumulator replacement. The mesh layer
        reads this flag in poll_node to upgrade "get" (differential) to
        "fget" (full state snapshot) so that ALL feature sets are present
        in the response that resets the accumulator — not just the feature
        sets whose values changed since the last poll.

        Without this upgrade, a differential poll after re-registration may
        return only the feature sets that changed (e.g. just "node") and
        the accumulator replacement would lose the device's other features,
        causing _reconcile_sub_aggregates to incorrectly remove sub-aggregates
        that are still present on the device.
        """
        return self._needs_reclassification

    # -- Expected-down state (gateway-initiated reboot/OTA suppression) -------

    def mark_expected_down(
        self,
        deadline_epoch: float,
        cause: ExpectedDownCause,
        skip_from_epoch: float | None = None,
        set_at_epoch: float | None = None,
    ) -> None:
        """Mark this device as expected-down until deadline.

        Replaces any prior expected-down state. ``skip_from_epoch`` is the
        moment poll suppression begins; ``None`` means
        "suppress immediately" (skip_from = arm time). ``set_at_epoch``
        preserves the original arm time when an existing window is being
        promoted in place (skip_from moved up); ``None`` stamps now.
        """
        from src.core.shared.clock import epoch as _epoch

        _now = _epoch()
        _set_at = _now if set_at_epoch is None else set_at_epoch
        self._expected_down = ExpectedDownStatus(
            deadline_epoch=deadline_epoch,
            cause=cause,
            set_at_epoch=_set_at,
            skip_from_epoch=(_now if skip_from_epoch is None else skip_from_epoch),
        )

    def is_expected_down(self) -> bool:
        """True if the device is within an expected-down window that
        has not yet expired.

        Lazy expiry: if the deadline has passed this returns False, but the
        stored object is NOT cleared here (that happens via clear_expected_down
        or the next mark_expected_down). This keeps is_expected_down idempotent
        and pure-read.
        """
        if self._expected_down is None:
            return False
        from src.core.shared.clock import epoch as _epoch

        return not self._expected_down.is_expired(_epoch())

    def is_poll_suppressed(self) -> bool:
        """True while the poll loop must skip this device.

        skip_from <= now < deadline. Distinct from is_expected_down(),
        which is True from arm time (drives the chip and fleet counts).
        """
        if self._expected_down is None:
            return False
        from src.core.shared.clock import epoch as _epoch

        return self._expected_down.is_suppressed(_epoch())

    def expected_down_status(self) -> ExpectedDownStatus | None:
        """Return the current expected-down status object, or None if not set.

        Note: the returned status may have an elapsed deadline; callers that
        need the boolean check should use is_expected_down(). This method is
        for view-model rendering (cause/deadline/elapsed fields).
        """
        return self._expected_down

    def clear_expected_down(self) -> None:
        """Clear any expected-down state. Idempotent (safe to call when None)."""
        self._expected_down = None

    # -- Confirmation tracking (rejoin signal) ---------------------------------

    def has_been_confirmed(self) -> bool:
        """True if this device has had at least one successful CoAP
        response since gateway boot.

        Used by RejoinDispatcher to distinguish first registrations
        (never polled) from re-registrations (was confirmed, went away,
        came back).
        """
        return self._has_been_confirmed

    def mark_confirmed(self) -> None:
        """Record that this device has responded to at least one poll.

        Called by the ingestion pipeline on the first (and every subsequent)
        successful CoAP response. Idempotent.
        """
        self._has_been_confirmed = True

    @property
    def motion(self) -> MotionObservation:
        """Inter-poll motion value change, refreshed by ``observe_motion`` per applied poll."""
        return self._motion

    def observe_motion(self, observed_at: float | None) -> None:
        """Record how far the accumulated motion value moved since the last call.

        The value is the first registered kind's motion source
        (``DeviceKind.motion_source``) the node reports the feature set of.
        Called by the registry once per applied online poll, after the poll's
        feature data has been merged, so the delta is always "since the
        previous poll". A poll that carried no new value leaves the
        accumulated value where it was and therefore reads as a delta of 0.0.
        """
        raw = next(
            (data.get(prop) for fs, prop in motion_sources() if (data := self._feature_data.get(fs)) is not None),
            None,
        )
        cur = float(raw) if isinstance(raw, int | float) and not isinstance(raw, bool) else None
        prev = self._motion.cur_ang
        delta = cur - prev if cur is not None and prev is not None else None
        self._motion = MotionObservation(prev_cur_ang=prev, cur_ang=cur, delta_deg=delta, observed_at=observed_at)

    def merge_feature_data(
        self,
        feature_name: str,
        data: dict[str, Any],
        *,
        reported_at: float | None = None,
    ) -> None:
        """Merge differential poll data into accumulated feature set state.

        Last-write-wins on the per-property level. Sparse-delta wire forms
        are resolved upstream at the codec boundary; this method receives
        only canonical Python types.

        ``reported_at`` is the epoch at which the device put these values on
        the wire. A key takes it when this report is news — the key is new,
        its value differs from the one held, or it has no stamp yet (it was
        hydrated gateway-side). A value carried unchanged, on a full read or
        as a named target, keeps its earlier stamp: the stamp answers "when
        did this last change", which is what the deadband already gives on
        a differential poll and what a frozen-at-source reading needs to
        show its age through the full reads a rejoin or a Refresh forces.
        Keys not in ``data`` keep theirs. Left ``None`` for a merge that is
        not a device report, so a value the device never said has no age.

        Special case: if ``_needs_reclassification`` is set on entry, REPLACE
        the accumulator with just this feature instead of appending. The flag
        is single-shot — cleared after the replace — so the remaining
        feature sets in the same poll fall through to the accumulate branch
        and end up unioned with the just-replaced set.
        """
        if self._needs_reclassification:
            self._feature_set_names = {feature_name}
            self._feature_data = {feature_name: dict(data)}
            self._reported_at = {feature_name: dict.fromkeys(data, reported_at)} if reported_at is not None else {}
            self._needs_reclassification = False
            return

        self._feature_set_names.add(feature_name)
        existing = self._feature_data.get(feature_name)
        if existing is None:
            existing = {}
            self._feature_data[feature_name] = existing
        if reported_at is not None:
            stamps = self._reported_at.setdefault(feature_name, {})
            for key, value in data.items():
                if key not in existing or existing[key] != value or key not in stamps:
                    stamps[key] = reported_at
        existing.update(data)

    def set_authoritative_feature_set(self, names: set[str]) -> set[str]:
        """Prune the accumulator to a known-authoritative feature-set membership.

        Used when the gateway has just received an authoritative declaration
        of which feature sets the device is currently running (decoded from
        ``node.featSets``). Removes any accumulated feature set whose
        name is not in ``names``; does NOT add empty entries for names not yet
        seen — those will populate naturally on subsequent polls.

        Also clears ``_needs_reclassification``: an authoritative declaration
        supersedes the single-shot replace-on-first-merge fallback.

        Returns the set of feature-set names that were removed.
        """
        removed = self._feature_set_names - names
        for name in removed:
            self._feature_set_names.discard(name)
            self._feature_data.pop(name, None)
            self._reported_at.pop(name, None)
        self._needs_reclassification = False
        return removed

    def prune_properties(self, feature_name: str, keep: Iterable[str]) -> set[str]:
        """Drop the set's properties not in ``keep``; returns their names.

        For a set whose schema changed under the node (a set learned from a
        bundle, after the node moved to another version of it): a property the
        running schema lacks is no longer reported, so a value kept for it
        would read as current forever.
        """
        data = self._feature_data.get(feature_name)
        if data is None:
            return set()
        removed = set(data) - set(keep)
        for name in removed:
            data.pop(name, None)
            self._reported_at.get(feature_name, {}).pop(name, None)
        return removed

    # -- Queries --------------------------------------------------------------

    def get_feature_data(self, feature_name: str) -> dict[str, Any] | None:
        """Get accumulated data for a feature set, or None if never seen."""
        data = self._feature_data.get(feature_name)
        return dict(data) if data is not None else None

    def get_all_feature_data(self) -> dict[str, dict[str, Any]]:
        """Get all feature set data as {feature_name: {prop: value}}."""
        return {name: dict(data) for name, data in self._feature_data.items()}

    def get_all_reported_at(self) -> dict[str, dict[str, float]]:
        """When each property was last on the wire, as {feature_name: {prop: epoch}}.

        A property present in ``get_all_feature_data`` and absent here was
        hydrated gateway-side, never reported by the device.
        """
        return {name: dict(stamps) for name, stamps in self._reported_at.items()}

    def has_feature(self, feature_name: str) -> bool:
        """True if this device has reported data for the named feature set."""
        return feature_name in self._feature_data


class NodeRegistry:
    """Collection of Node instances indexed by device_id (MAC).

    Provides get, get_or_create, and query methods. Owns the lifecycle
    of Node objects — no one else creates them.
    """

    def __init__(self) -> None:
        self._nodes: dict[str, Node] = {}
        self._node_index: Any = None  # NodeIndex | None — late-bound by DeviceRegistry
        self._unregister_observers: list[Callable[[str], None]] = []

    def set_node_index(self, node_index: Any) -> None:
        """Attach a NodeIndex for MAC↔node lookups (late-bound).

        Called by DeviceRegistry during composition to give NodeRegistry access
        to the global MAC↔node mapping without introducing a domain-layer
        circular import.
        """
        self._node_index = node_index

    def node_for_mac(self, mac: str) -> str | None:
        """Return the node_id commissioned to a device MAC, or None.

        Used by the alarm status-change observer to resolve the
        device identity for the node-scoped AlarmManager. Returns None
        either when the MAC is unknown or when the NodeRegistry has no
        attached NodeIndex (e.g. in unit tests that don't wire one in).
        """
        if self._node_index is None:
            return None
        return self._node_index.node_for(mac)  # type: ignore[no-any-return]

    def device_for_node(self, node_id: str) -> str | None:
        """Return the device MAC commissioned to a node_id, or None.

        Reverse of node_for_mac. Used by a route that names a node but
        must read the device's current feature data from its live Node.
        Returns None when
        the node is unknown or when no NodeIndex is attached (e.g. unit
        tests that do not wire one in) — callers fall back to treating the
        node_id as the device_id, matching the auto-commissioned-node case
        where the two are identical.
        """
        if self._node_index is None:
            return None
        return self._node_index.device_for(node_id)  # type: ignore[no-any-return]

    def get(self, device_id: str) -> Node | None:
        """Get a Node by device_id, or None if not registered."""
        return self._nodes.get(device_id)

    def get_feature_data_snapshot(self, device_id: str) -> dict[str, dict[str, Any]]:
        """Return a snapshot of a node's feature_data, or {} if unknown.

        Used by the mesh-transport ingestion path to give the codec the
        per-node prior state it needs to resolve sparse-array deltas.

        The top-level dict and each per-feature inner dict are fresh copies
        (top-level via dict() here, inner via Node.get_all_feature_data).
        However, list values inside the inner dicts are *aliased* with the
        node's storage — callers must not mutate those lists in place
        (no append, no in-place index assignment). Read them, or replace
        the entry with a new list.
        """
        node = self._nodes.get(device_id)
        if node is None:
            return {}
        return dict(node.get_all_feature_data())

    def get_or_create(self, device_id: str) -> Node:
        """Get an existing Node or create a new one."""
        node = self._nodes.get(device_id)
        if node is None:
            node = Node(device_id)
            self._nodes[device_id] = node
            log.debug("Created Node for %s", device_id)
        return node

    def add_unregister_observer(self, cb: Callable[[str], None]) -> None:
        """Register a callback fired when a node is removed from the registry.

        Callbacks are invoked synchronously inside ``remove``, after the node
        has been popped from the internal dict. Exceptions are caught and
        logged at WARNING level so a misbehaving observer never prevents
        node cleanup from completing.
        """
        self._unregister_observers.append(cb)

    def remove(self, device_id: str) -> None:
        """Remove a Node from the registry and notify unregister observers."""
        self._nodes.pop(device_id, None)
        for cb in self._unregister_observers:
            try:
                cb(device_id)
            except Exception:  # noqa: BLE001 — intentional: misbehaving observers must not block node cleanup
                log.warning("unregister_observer raised for %s", device_id, exc_info=True)

    def all(self) -> list[Node]:
        """Return all registered Nodes."""
        return list(self._nodes.values())

    def online(self) -> list[Node]:
        """Return all Nodes with online status."""
        return [n for n in self._nodes.values() if n.is_online]

    def count(self) -> int:
        """Total number of registered Nodes."""
        return len(self._nodes)

    def count_online(self) -> int:
        """Number of online Nodes."""
        return sum(1 for n in self._nodes.values() if n.is_online)
