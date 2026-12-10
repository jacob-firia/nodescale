# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Reduce one device's property sync states to the single thing to say about it.

The site list has one row per device and no room for a per-property table, but
"is anything on this device unconverged?" is exactly the question an operator
asks after a bulk job or a batch of edits: they want to know which rows to open,
not to open all of them.

So each row carries at most one sync status — the most salient one — and the
frontend renders it with the shared vocabulary every other surface uses. A
converged device says nothing at all, because a chip on every row would be
noise and would stop meaning "look here".

The status alone is not enough to word the chip. "Pending" on a persistent
value means the gateway is re-sending it on every poll and will keep doing so;
on a one-shot command it means the opposite — it goes out on the next poll,
once, and is failed outright if that poll misses. One wording for both would
announce a retry loop that does not exist after pressing Identify, during the
seconds in which nothing has gone wrong. So the summary also carries whether
the property behind it persists, and the frontend picks its wording from that.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from src.core.devices.enums import SyncStatusEnum
from src.core.devices.rules.property_judgment import resolve_access

if TYPE_CHECKING:
    from collections.abc import Mapping

# Most salient first. A failed write needs a person; an offline one is waiting
# on the radio and will not move until it comes back; the rest are ordinary
# in-flight states that resolve on their own as the device echoes the value.
# SYNCED is absent on purpose — it is the absence of anything to say.
_SALIENCE: tuple[str, ...] = (
    SyncStatusEnum.ERROR.value,
    SyncStatusEnum.OFFLINE.value,
    SyncStatusEnum.SENT.value,
    SyncStatusEnum.PENDING.value,
)


@dataclass(frozen=True)
class SyncSummary:
    """The single thing a device row says about its unconverged writes."""

    status: str
    """One of the salience-ranked statuses; never ``synced``."""

    is_persistent: bool
    """
    Whether a persistent (RW_NV) property carries that status.

    True when at least one does, even if one-shots share the status. The
    persistent wording is the stronger claim — "the gateway is still re-sending
    this" — and it is true as long as any such write is in fact still riding
    the poll, so this errs toward the reading that stays accurate.
    """


def summarize_sync_states(states: Mapping[str, Mapping[str, Any]]) -> SyncSummary | None:
    """The one status worth showing for a device, or None when all is well.

    Takes the nested ``{feature_set: {property: state}}`` shape a
    ``PropertySyncManager`` hands out; each state needs only a ``sync_status``
    that is a :class:`SyncStatusEnum` or its string value. Persistence is not
    read off the state — it is a fact about the property, looked up in the
    feature registry from the keys of the mapping itself.

    An unrecognised status is ignored rather than guessed at. Firmware and this
    module are versioned separately, and inventing a salience for a state we do
    not know is how a row ends up shouting about something benign.
    """
    # status -> whether any persistent property is in it.
    seen: dict[str, bool] = {}
    for feature_set, props in states.items():
        for prop_name, state in props.items():
            raw = getattr(state, "sync_status", None)
            value = getattr(raw, "value", raw)
            if not isinstance(value, str):
                continue
            _, is_persistent, _ = resolve_access(feature_set, prop_name)
            seen[value] = seen.get(value, False) or is_persistent

    for status in _SALIENCE:
        if status in seen:
            return SyncSummary(status=status, is_persistent=seen[status])
    return None
