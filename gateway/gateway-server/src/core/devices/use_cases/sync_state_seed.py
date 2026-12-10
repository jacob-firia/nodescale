# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Rebuild a device's in-memory sync state from the durable table.

A PropertySyncManager is created lazily, the first time anything asks about a
device, so there is no startup moment at which state could be pushed into one.
The seed is therefore pulled: CommandsManager calls this on first construction
and installs whatever the table remembers.

What this restores is not just the desired values — those were already being
replayed from the nv_config blob — but the shape of the episode around them:
how many attempts a property has burned, when its backoff next expires, when
its unconverged episode began, and whether it has already escalated. Before
this, every restart told the operator that a property which had been failing
for an hour had been failing since boot, and re-escalated it into the device
event log.

A set learned from the bundle a node runs is not in the compiled registry, and
after a restart the gateway does not know which bundle a node runs until the
node next answers. So the seed on first construction restores only compiled
sets, and ``make_learned_write_restorer`` restores the learned rows on the first
poll that shows the node's learned sets: a learned write still pending at the
restart is sent on the poll after.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.core.devices.node_queries import get_config_by_device_id
from src.core.devices.records import PropertySyncSnapshot
from src.core.devices.use_cases.commands.commands_domain import PropertySyncState, SyncStatus
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.mesh.feature_data import FEATURES

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from src.core.devices.ports import MeshServicePort, StorePort

log = logging.getLogger(__name__)


def _access_for(feature_set: str, prop: str) -> Any | None:
    """Look the property's access flags up in the feature registry.

    Access is a fact about the data model, not about a sync episode, so it is
    read from the registry rather than persisted alongside the episode. A
    property the registry no longer knows — a feature set dropped by a firmware
    update — returns None and is skipped: restoring a target the device can no
    longer accept would retry forever against nothing.
    """
    fs = FEATURES.get(feature_set)
    if fs is None:
        return None
    prop_desc = fs.get_prop_by_name(prop)
    return None if prop_desc is None else prop_desc.access


def _learned_access(learned: Mapping[str, Any], feature_set: str, prop: str) -> Any | None:
    """A learned property's access flags, from the set the node's bundle declares; None if it has none."""
    prop_desc = learned[feature_set].get_prop_by_name(prop)
    return None if prop_desc is None else prop_desc.access


def _enum_or_none(enum_cls: Any, value: Any) -> Any | None:
    if value is None:
        return None
    try:
        return enum_cls(value)
    except ValueError:
        return None


def _restored_status(stored: str | None) -> SyncStatus:
    """Map a persisted status onto the one the restarted process should hold.

    Everything round-trips except OFFLINE, which becomes PENDING. OFFLINE is a
    claim about a connection this process never had — it was recorded by a
    gateway that has since died, and the manager restoring it starts out
    believing the device is reachable, so the ONLINE transition that would
    normally re-queue an offline write never fires. Left as OFFLINE the target
    is invisible to ``get_pending_desired_data`` and simply never sent.

    PENDING is the honest restart state: the gateway wants to send this and has
    not yet. If the device really is unreachable, the first poll marks it
    OFFLINE again, which costs one cycle and no lost intent.

    A stored status this enum does not have — ``awaiting_verify`` or
    ``out_of_sync``, which an older gateway's database may hold — also lands
    on PENDING, via ``_enum_or_none`` returning None. Both mean "written and
    not confirmed", which is what PENDING means, so such a row seeds as the
    state it records.
    """
    status = _enum_or_none(SyncStatus, stored) or SyncStatus.PENDING
    return SyncStatus.PENDING if status == SyncStatus.OFFLINE else status


def build_states(
    snapshot: PropertySyncSnapshot, learned: Mapping[str, Any] | None = None
) -> dict[str, dict[str, PropertySyncState]]:
    """Turn a persisted snapshot back into PropertySyncManager state.

    Only entries carrying a desired value produce state — a reported-only
    entry records what the device said, which the next poll will say again,
    and is not something to converge on.

    ``learned`` (set name to FeatureSet) is the node's learned sets when they
    are known: given, only their rows are built, with access from the learned
    schema; left out, only the compiled sets' rows are.
    """
    states: dict[str, dict[str, PropertySyncState]] = {}

    for feature_set, props in snapshot.entries.items():
        if learned is not None and (feature_set in FEATURES or feature_set not in learned):
            continue
        for prop, entry in props.items():
            if not entry.has_desired():
                continue
            access = _access_for(feature_set, prop) if learned is None else _learned_access(learned, feature_set, prop)
            if access is None:
                log.info(
                    "Skipping seed of %s.%s: not in the current feature registry",
                    feature_set,
                    prop,
                )
                continue

            status = _restored_status(entry.sync_status)
            state = PropertySyncState(
                desired=entry.desired,
                sync_status=status,
                access=access,
                auto_captured=entry.auto_captured,
                source_kind=_enum_or_none(SourceKind, entry.source_kind),
                source_subsystem=_enum_or_none(SourceSubsystem, entry.source_subsystem),
            )
            state.undo_value = entry.undo_value
            # Not a constructor argument on purpose: PropertySyncState stamps
            # queued_at at construction, which is right for a new target and
            # wrong for a restored one. The restored episode kept its original
            # start, so its age survives the restart.
            state.queued_at = entry.queued_at

            states.setdefault(feature_set, {})[prop] = state

    return states


def make_sync_state_seed(store: StorePort) -> Callable[[str], dict[str, dict[str, PropertySyncState]]]:
    """Return the seed callable CommandsManager consults on first construction."""

    def seed(device_id: str) -> dict[str, dict[str, PropertySyncState]]:
        config = get_config_by_device_id(store, device_id)
        if config is None:
            return {}
        snapshot = store.get(PropertySyncSnapshot, config.node_id)
        if snapshot is None:
            return {}
        states = build_states(snapshot)
        if states:
            log.info(
                "Restored %d property sync states for %s from the sync table",
                sum(len(p) for p in states.values()),
                device_id,
            )
        return states

    return seed


def make_learned_write_restorer(
    store: StorePort, mesh_service: MeshServicePort
) -> Callable[[Any, dict[str, Any]], None]:
    """Return a mesh update callback that restores each node's learned-set rows once their sets are known.

    A device is settled the first time it is seen with nothing to restore (no
    stored desired value outside the compiled registry), or once its rows are
    restored; it is not looked at again until the gateway restarts. Restored
    rows never replace a live entry, so a write made since the restart wins.
    """
    settled: set[str] = set()

    def restore(node: Any, _update: dict[str, Any]) -> None:
        device_id = getattr(node, "mac", None)
        if device_id is None or device_id in settled:
            return
        config = get_config_by_device_id(store, device_id)
        snapshot = store.get(PropertySyncSnapshot, config.node_id) if config is not None else None
        waiting = {
            name
            for name, props in (snapshot.entries.items() if snapshot is not None else ())
            if name not in FEATURES and any(entry.has_desired() for entry in props.values())
        }
        if not waiting:
            settled.add(device_id)
            return
        learned = dict(mesh_service.node_learned_sets(device_id))
        if not waiting & learned.keys():
            return  # the node has not shown its bundle yet
        assert snapshot is not None
        states = build_states(snapshot, learned)
        mesh_service.seed_sync_states(device_id, states)
        settled.add(device_id)
        log.info(
            "Restored %d learned property sync states for %s once its sets were known",
            sum(len(p) for p in states.values()),
            device_id,
        )

    return restore
