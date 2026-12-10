# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Snapshot each device's per-property sync facts into the durable table.

Runs once per poll, per device. Builds the whole picture — the operator's
standing targets and retry ladder from the PropertySyncManager, the device's
reported RW_NV values from the node aggregate — compares it against what the
Store already holds, and writes only if something moved.

That equality gate is the load-bearing part. Polls arrive every few seconds
per device and almost all of them change nothing; a snapshot written
unconditionally would be roughly seventeen thousand commits a day per site
against a database on an SD card in a field cabinet.

The alternative shape — having PropertySyncManager write through on each state
transition — was rejected because those transitions happen in a dozen places
inside the state machine, and each would have needed its own save call with
its own chance to be forgotten. One gate in one place is both cheaper and
harder to get wrong.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from src.core.devices.node_queries import get_config_by_device_id
from src.core.devices.records import PropertySyncEntry, PropertySyncSnapshot
from src.core.devices.use_cases.commands.commands_domain import filter_nv_properties, is_orchestration_owned

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import StorePort
    from src.core.devices.use_cases.property_sync_manager import CommandsManager

log = logging.getLogger(__name__)


def _entry_for(state: Any, reported: Any, stored: PropertySyncEntry | None = None) -> PropertySyncEntry:
    """Fold one in-memory sync state and its reported value into a record.

    ``stored`` is the entry already in the table. It is consulted only when
    there is no live state, and only to carry a standing target forward.

    Absent state does not mean absent intent. Detached mode and both dev reset
    endpoints empty a device's live sync state on purpose, and every poll after
    one of those would otherwise rewrite the row with the operator's target
    replaced by nothing — irreversibly, since the next auto-capture then seeds
    the device's own reported value as the target. A hand-placed map position
    becomes wherever the GPS says the device is.

    The whole stored entry is carried, not just ``desired``: ``sync_status``
    left empty re-seeds as PENDING and re-pushes an already-converged target,
    ``queued_at`` is the only answer to "how long has this been unconfirmed?",
    and ``undo_value`` is what Undo resolves to after a restart.
    """
    if state is None:
        if stored is not None and stored.has_desired():
            return replace(stored, reported=reported)
        return PropertySyncEntry(reported=reported)

    status = getattr(state.sync_status, "value", state.sync_status)
    return PropertySyncEntry(
        desired=state.desired,
        reported=reported,
        sync_status=status,
        undo_value=state.undo_value,
        queued_at=state.queued_at,
        source_kind=getattr(state.source_kind, "value", state.source_kind),
        source_subsystem=getattr(state.source_subsystem, "value", state.source_subsystem),
        auto_captured=state.auto_captured,
    )


def build_snapshot(
    node_id: str,
    sync_states: dict[str, dict[str, Any]],
    reported_nv: dict[str, dict[str, Any]],
    existing: PropertySyncSnapshot | None = None,
) -> PropertySyncSnapshot:
    """Merge desired-side sync states and reported NV values into one snapshot.

    Every property named by either side gets an entry: a device can report a
    value nobody asked for, and an operator can ask for one the device has not
    echoed yet. Both are facts worth keeping.

    ``existing`` is the snapshot already in the table. A property with no live
    state keeps whatever target it holds there, because an emptied sync
    manager means "nothing is riding the wire", not "the operator never asked".

    Orchestration-owned properties (the firmware rollout targets) are recorded
    on the reported side only. Firmware clears them on its own once a rollout
    finishes, so a persisted target is not a standing intent — it would be a
    stale value, pushed to the device again on every restart.
    """
    entries: dict[str, dict[str, PropertySyncEntry]] = {}

    feature_sets = set(sync_states) | set(reported_nv)
    for feature_set in feature_sets:
        states = sync_states.get(feature_set, {})
        reported = reported_nv.get(feature_set, {})
        props: dict[str, PropertySyncEntry] = {}

        # The loop set is deliberately *not* widened to include properties
        # only the stored snapshot knows. A delivered fire-and-forget write is
        # removed from live state precisely so it stops being reported, and it
        # reaches the table only by falling out of this loop.
        for prop in set(states) | set(reported):
            if is_orchestration_owned(feature_set, prop):
                # Reported-only, and never carried forward. Firmware clears
                # these itself once a rollout finishes, so reading the stored
                # entry here would re-arm a completed rollout on every poll
                # through the same door this guard opens.
                entry = _entry_for(None, reported.get(prop))
            else:
                stored = existing.get(feature_set, prop) if existing is not None else None
                entry = _entry_for(states.get(prop), reported.get(prop), stored)
            # A property with neither side carries no information.
            if entry.desired is None and entry.reported is None:
                continue
            props[prop] = entry

        if props:
            entries[feature_set] = props

    return PropertySyncSnapshot(node_id=node_id, entries=entries)


def make_property_sync_handler(
    node_registry: NodeRegistry,
    commands_manager: CommandsManager,
    learned_sets: Callable[[str], Mapping[str, Any]] | None = None,
) -> Callable[[StorePort, PollResult], None]:
    """Return the per-poll handler that keeps the sync table current.

    ``learned_sets`` gives a node's learned sets by name, so a learned set's
    reported values are recorded like a compiled set's, and a learned write
    still pending at a restart keeps its stored target once the node answers
    (``build_snapshot`` carries a stored target for a property it sees).
    """

    def handler(store: StorePort, result: PollResult) -> None:
        config = get_config_by_device_id(store, result.device_id)
        if config is None:
            return

        node = node_registry.get(result.device_id)
        learned = dict(learned_sets(result.device_id)) if learned_sets is not None else {}
        reported_nv = filter_nv_properties(node.get_all_feature_data(), learned) if node is not None else {}

        manager = commands_manager.get_existing_sync_manager(result.device_id)
        sync_states = manager.get_all_property_sync_states() if manager is not None else {}

        # Read before building, not after: the snapshot needs the stored
        # targets to carry them forward. The change gate below then reuses the
        # same read, so this costs nothing.
        current = store.get(PropertySyncSnapshot, config.node_id)
        snapshot = build_snapshot(config.node_id, sync_states, reported_nv, current)

        # The change gate. Frozen dataclasses and plain dicts compare by value,
        # so this is a deep comparison of everything the table holds.
        if current is not None and current.entries == snapshot.entries:
            return
        if current is None and not snapshot.entries:
            return

        store.put(PropertySyncSnapshot, config.node_id, snapshot, source="property_sync_handler")

    return handler
