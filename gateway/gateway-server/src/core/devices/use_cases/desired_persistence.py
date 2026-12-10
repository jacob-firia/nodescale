# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Make an accepted write durable at the moment it is accepted.

The per-poll snapshot handler keeps the sync table current for anything the
gateway is actively polling, which covers almost everything — but not a write
to a device the mesh has no registry entry for. That registry is in-memory and
built only from registration RPCs, so after a gateway restart *every* device is
unregistered until it announces itself. A write in that window produces no
PropertySyncManager, no poll result, and therefore no snapshot.

So the write path carries the intent itself. It writes the desired side
directly, so the operator's target is durable the instant the API accepts it
rather than whenever the next poll happens to run — which also covers a
gateway that dies between an accepted write and the next poll.

The reported side is untouched here. Only the device can say what it is
running, and this function is only ever called by something that just decided
what it *should* be running.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

from src.core.devices.records import PropertySyncEntry, PropertySyncSnapshot
from src.core.devices.use_cases.commands.commands_domain import (
    filter_nv_properties,
    is_orchestration_owned,
    values_equal,
)
from src.core.shared.clock import epoch

if TYPE_CHECKING:
    from collections.abc import Mapping

    from src.core.devices.ports import StorePort


def _entry_for_write(
    existing: PropertySyncEntry | None,
    desired: Any,
    sync_status: str | None,
    source_kind: str | None,
    source_subsystem: str | None,
    queued_at_hint: float | None = None,
) -> PropertySyncEntry:
    """Fold a newly accepted target into whatever the table already held.

    The reported value survives — the device has not changed just because the
    operator asked it to. The fields describing the *episode* restart only when
    the target actually moves: its clock starts then, and its Undo seed is
    whatever the device was last known to be running before that target was
    accepted.

    Re-accepting the target that is already outstanding is the same episode
    continuing, not a new one, and carrying its clock over matters twice. The
    caller's change gate compares whole entries, so a restamped clock would
    make a bulk job that re-sends an identical row commit once per device per
    repeat. And STUCK is derived from this timestamp — if pressing Apply again
    reset it, an operator retrying a device that never converges would keep
    resetting the very clock meant to expose it, hiding the fault for as long
    as they kept trying.

    ``queued_at_hint`` is the live ``PropertySyncState``'s own stamp, passed
    down so that one episode has one clock rather than two a millisecond
    apart. Without it this function minted its own, which meant the value the
    API reported before a restart and the value it reported after — restored
    from this table — were different timestamps for the same write. The gap is
    far too small to matter against STUCK's threshold, but a fact with two
    producers has no defined answer, and this one is read across a process
    boundary where the disagreement becomes visible. It stays optional because
    the never-registered-device path has no live state to take a stamp from;
    there this function is the only producer, and minting one is correct.
    """
    reported = existing.reported if existing is not None else None
    # A pre-collapse row restored from the database has no queued_at; treat the
    # episode as starting now rather than carrying None forward, so its age is
    # merely understated once instead of unknowable forever.
    if existing is not None and existing.queued_at is not None and values_equal(existing.desired, desired):
        undo_value, queued_at = existing.undo_value, existing.queued_at
    else:
        undo_value, queued_at = reported, (queued_at_hint if queued_at_hint is not None else epoch())
    return PropertySyncEntry(
        desired=desired,
        reported=reported,
        sync_status=sync_status,
        undo_value=undo_value,
        queued_at=queued_at,
        source_kind=source_kind,
        source_subsystem=source_subsystem,
    )


def record_desired(
    store: StorePort,
    node_id: str,
    sync_states: dict[str, dict[str, dict[str, Any]]],
    *,
    source_kind: str | None = None,
    source_subsystem: str | None = None,
    learned: Mapping[str, Any] | None = None,
) -> bool:
    """Persist the desired side of an accepted write. Returns True if it wrote.

    ``sync_states`` is the per-property state map the write path already builds
    to return to its caller — the real one from the PropertySyncManager when a
    node exists, the synthesized offline one when it does not. Both carry
    ``desired`` and ``syncStatus``, which is all the table needs; the retry
    ladder's own fields are maintained by the poll handler from there on.

    Only RW_NV properties are recorded. A set learned from the node's bundle
    is not in the compiled model, so its access comes from ``learned`` (the
    node's learned sets); without them a learned write would never reach the
    table and a gateway restart would drop it. The table is the durable home for
    settings that outlive a reboot; a one-shot command is deliberately not one
    of them, and persisting it would resurrect it on the next restart.

    Orchestration-owned properties are never recorded as desired either.
    Firmware clears them once a rollout finishes, so a stored target for one is
    not a standing intent but a stale value waiting to be re-pushed forever.
    """
    # Test doubles predate the predicate; a store that cannot answer is assumed
    # able to hold the record, which is what it was before the table existed.
    if not getattr(store, "is_registered", lambda _t: True)(PropertySyncSnapshot):
        return False

    # Decide what is worth persisting before touching the store, so a batch
    # that turns out to hold nothing durable costs no read.
    desired_by_prop = {
        feature_set: {
            prop: state.get("desired")
            for prop, state in props.items()
            if isinstance(state, dict) and not is_orchestration_owned(feature_set, prop)
        }
        for feature_set, props in sync_states.items()
    }
    nv_only = filter_nv_properties({fs: props for fs, props in desired_by_prop.items() if props}, learned)
    if not nv_only:
        return False

    current = store.get(PropertySyncSnapshot, node_id)
    entries = {fs: dict(props) for fs, props in (current.entries if current else {}).items()}

    changed = False
    for feature_set, props in nv_only.items():
        for prop, desired in props.items():
            entry = _entry_for_write(
                entries.get(feature_set, {}).get(prop),
                desired,
                sync_states[feature_set][prop].get("syncStatus"),
                source_kind,
                source_subsystem,
                sync_states[feature_set][prop].get("queuedAt"),
            )
            if entries.setdefault(feature_set, {}).get(prop) == entry:
                continue
            entries[feature_set][prop] = entry
            changed = True

    if not changed:
        return False

    snapshot = replace(current, entries=entries) if current else PropertySyncSnapshot(node_id, entries)
    store.put(PropertySyncSnapshot, node_id, snapshot, source="set_device_properties")
    return True
