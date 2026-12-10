# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Confirmation fold for bulk jobs — "accepted" is not "confirmed".

A bulk task completes when the canonical write is *accepted* into the twin.
The device only *confirms* it when its reported value echoes the commanded one
on a later poll (~5s single device, tens of seconds across a paced fleet). The
twin already tracks that per property (``PropertySyncManager``:
PENDING → SENT → SYNCED / OFFLINE / DRIFT_*), but nothing aggregated it, so
every UI on top of bulk jobs was forced to return to idle on dispatch-accept
and render stale reported values as the outcome of the click.

This module is the pure fold: given what a job commanded plus each target's
reported values and sync states, produce a per-task confirmation status and the
job-level phase + counts. No I/O, no framework — the query layer resolves
devices and calls in here.

Both allowlisted fleet properties are RW_NV, so a silent device simply stays
``pending`` — the value rides every poll until it is echoed. That folds to
*awaiting echo*: still delivering, not failed.

That leaves the job with no state-based way to stop — a device that never
confirms would hold it in ``confirming`` indefinitely. So the stop condition is
a clock, not a state: once ``CONFIRMATION_WINDOW_SEC`` has passed since dispatch
finished, the job reports what it has ("N confirmed, M still converging") and
hands the rest off to the per-device sync indicators, which go on tracking them
long after any one job is over.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.core.devices.enums import ConfirmationPhase, ConfirmationStatus
from src.core.devices.use_cases.commands.commands_domain import SyncStatus, values_equal
from src.core.shared.bulk_jobs.state import TaskStatus

__all__ = [
    "DeviceConfirmationView",
    "JobConfirmation",
    "fold_job_confirmation",
    "fold_task_confirmation",
]

# Sync states that mean the write is not going to land without something
# changing. PENDING is deliberately absent, however long it has been pending:
# the gateway is still sending it on every poll, so reporting it as diverged
# tells an operator their fleet command failed on a device where it is merely
# still in transit.
_DIVERGED_SYNC_STATES: frozenset[SyncStatus] = frozenset({SyncStatus.ERROR})

CONFIRMATION_WINDOW_SEC: float = 180.0
"""How long after dispatch a job keeps waiting for echoes before reporting.

A device polled on the default 5s cycle confirms within a poll or two, and the
Twin Wins verify window adds ~15-20s on top. Three minutes is roughly an order
of magnitude of headroom over that, and short enough that an operator gets a
verdict rather than an indefinite spinner. Anything unconfirmed by then is
unlikely to confirm within this job's attention span — and does not need to,
because the retry engine keeps working on it either way."""

# Task statuses that mean dispatch itself never succeeded — there is nothing to
# confirm, and the existing failure presentation already covers them.
_UNDISPATCHED_TASK_STATUSES: frozenset[TaskStatus] = frozenset(
    {TaskStatus.FAILED, TaskStatus.SKIPPED, TaskStatus.CANCELLED}
)

_IN_FLIGHT_TASK_STATUSES: frozenset[TaskStatus] = frozenset({TaskStatus.PENDING, TaskStatus.IN_PROGRESS})


@dataclass(frozen=True, slots=True)
class DeviceConfirmationView:
    """The slice of one target device the fold needs.

    ``reported`` is ``{feature_set: {prop_name: reported_value}}`` straight off
    the node's accumulated feature data. ``sync_states`` is
    ``{feature_set: {prop_name: PropertySyncState}}`` from the device's
    ``PropertySyncManager``. Either may be missing keys — an unknown device or
    a property the twin has never tracked reads as *awaiting echo*, never as
    confirmed.
    """

    reported: dict[str, dict[str, Any]]
    sync_states: dict[str, dict[str, Any]]


@dataclass(frozen=True, slots=True)
class JobConfirmation:
    """Job-level confirmation rollup."""

    phase: ConfirmationPhase
    confirmed_count: int
    awaiting_count: int
    queued_offline_count: int
    diverged_count: int
    per_task: dict[str, ConfirmationStatus]


def _fold_property(
    commanded_value: Any,
    reported_value: Any,
    sync_state: Any,
) -> ConfirmationStatus:
    """Confirmation status for a single commanded property."""
    sync_status = getattr(sync_state, "sync_status", None)
    if sync_status is SyncStatus.OFFLINE:
        return ConfirmationStatus.QUEUED_OFFLINE
    if sync_status in _DIVERGED_SYNC_STATES:
        return ConfirmationStatus.DIVERGED
    if values_equal(reported_value, commanded_value):
        return ConfirmationStatus.CONFIRMED
    return ConfirmationStatus.AWAITING_ECHO


def fold_task_confirmation(
    commanded: dict[str, dict[str, Any]] | None,
    task_status: TaskStatus,
    device: DeviceConfirmationView | None,
) -> ConfirmationStatus:
    """Confirmation status for one target device.

    A device is ``confirmed`` only when **every** commanded property's reported
    value equals the commanded value. Offline-queued and diverged states are
    reported ahead of a bare "awaiting" so the UI can be specific about why a
    device has not landed.
    """
    if task_status in _UNDISPATCHED_TASK_STATUSES:
        return ConfirmationStatus.NOT_DISPATCHED
    if task_status in _IN_FLIGHT_TASK_STATUSES:
        return ConfirmationStatus.AWAITING_ECHO
    if not commanded:
        # Mode jobs and any operation without a stored property batch: the
        # task's own terminal status is the only truth available.
        return ConfirmationStatus.CONFIRMED
    if device is None:
        return ConfirmationStatus.AWAITING_ECHO

    per_property = {
        _fold_property(
            commanded_value,
            device.reported.get(feature_set, {}).get(prop_name),
            device.sync_states.get(feature_set, {}).get(prop_name),
        )
        for feature_set, props in commanded.items()
        for prop_name, commanded_value in props.items()
    }

    # Worst-first: a device needing operator action outranks one merely offline,
    # and either outranks a plain wait.
    for status in (ConfirmationStatus.DIVERGED, ConfirmationStatus.QUEUED_OFFLINE, ConfirmationStatus.AWAITING_ECHO):
        if status in per_property:
            return status
    return ConfirmationStatus.CONFIRMED


def fold_job_confirmation(
    per_task: dict[str, ConfirmationStatus],
    task_statuses: dict[str, TaskStatus],
    seconds_since_dispatch: float | None = None,
) -> JobConfirmation:
    """Roll per-task confirmation up into a job phase + counts.

    Phase semantics (the UI's stop condition):

    - ``dispatching`` — at least one task has not been accepted yet.
    - ``confirming`` — all accepted, at least one still awaiting its echo, and
      the confirmation window has not run out.
    - ``confirmed`` — every dispatched task echoed, and none failed dispatch.
    - ``partial_confirmed`` — terminal with residue: a failed dispatch, a
      diverged device, a write parked on an offline device (which cannot
      confirm until reconnect), or devices still converging when the window
      closed.

    Args:
        seconds_since_dispatch: Elapsed time since the last task was dispatched.
            None means "no clock available" and the job waits on state alone,
            which is the pre-window behaviour — callers that can supply it
            should, or a device that never echoes holds the job open forever.
    """
    counts = {
        ConfirmationStatus.CONFIRMED: 0,
        ConfirmationStatus.AWAITING_ECHO: 0,
        ConfirmationStatus.QUEUED_OFFLINE: 0,
        ConfirmationStatus.DIVERGED: 0,
        ConfirmationStatus.NOT_DISPATCHED: 0,
    }
    for status in per_task.values():
        counts[status] += 1

    still_dispatching = any(status in _IN_FLIGHT_TASK_STATUSES for status in task_statuses.values())

    window_closed = seconds_since_dispatch is not None and seconds_since_dispatch >= CONFIRMATION_WINDOW_SEC

    if still_dispatching:
        phase = ConfirmationPhase.DISPATCHING
    elif counts[ConfirmationStatus.AWAITING_ECHO] > 0 and not window_closed:
        phase = ConfirmationPhase.CONFIRMING
    elif (
        counts[ConfirmationStatus.AWAITING_ECHO] > 0
        or counts[ConfirmationStatus.QUEUED_OFFLINE] > 0
        or counts[ConfirmationStatus.DIVERGED] > 0
        or counts[ConfirmationStatus.NOT_DISPATCHED] > 0
    ):
        phase = ConfirmationPhase.PARTIAL_CONFIRMED
    else:
        phase = ConfirmationPhase.CONFIRMED

    return JobConfirmation(
        phase=phase,
        confirmed_count=counts[ConfirmationStatus.CONFIRMED],
        awaiting_count=counts[ConfirmationStatus.AWAITING_ECHO],
        queued_offline_count=counts[ConfirmationStatus.QUEUED_OFFLINE],
        diverged_count=counts[ConfirmationStatus.DIVERGED],
        per_task=dict(per_task),
    )
