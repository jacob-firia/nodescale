# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the bulk-job confirmation fold.

The fold answers the question a bulk job's own status cannot: has the device
actually echoed the commanded value back? Hand-built sync states + reported
dicts only — no orchestrator, no HTTP, no mesh.
"""

from __future__ import annotations

from typing import Any

from src.core.devices.enums import ConfirmationPhase, ConfirmationStatus
from src.core.devices.rules.bulk_job_confirmation import (
    CONFIRMATION_WINDOW_SEC,
    DeviceConfirmationView,
    fold_job_confirmation,
    fold_task_confirmation,
)
from src.core.devices.use_cases.commands.commands_domain import SyncStatus
from src.core.shared.bulk_jobs.state import TaskStatus
from src.mesh.features_desc import NODE_SET

_SCAN_ON = {"tagctl": {"scan_en": True}}


class _FakeSyncState:
    """Minimal stand-in for PropertySyncState (only sync_status is read)."""

    def __init__(self, sync_status: SyncStatus) -> None:
        self.sync_status = sync_status


def _view(
    reported: dict[str, dict[str, Any]] | None = None,
    sync: dict[str, dict[str, SyncStatus]] | None = None,
) -> DeviceConfirmationView:
    sync_states = {
        fs: {prop: _FakeSyncState(status) for prop, status in props.items()} for fs, props in (sync or {}).items()
    }
    return DeviceConfirmationView(reported=reported or {}, sync_states=sync_states)


# ---------------------------------------------------------------------------
# Per-task fold
# ---------------------------------------------------------------------------


def test_reported_matches_command_is_confirmed() -> None:
    status = fold_task_confirmation(
        _SCAN_ON,
        TaskStatus.COMPLETED,
        _view(reported={"tagctl": {"scan_en": True}}, sync={"tagctl": {"scan_en": SyncStatus.SYNCED}}),
    )
    assert status is ConfirmationStatus.CONFIRMED


def test_accepted_but_stale_reported_is_awaiting_echo() -> None:
    """The dead-zone case: write accepted, device still reporting the old value."""
    status = fold_task_confirmation(
        _SCAN_ON,
        TaskStatus.COMPLETED,
        _view(reported={"tagctl": {"scan_en": False}}, sync={"tagctl": {"scan_en": SyncStatus.SENT}}),
    )
    assert status is ConfirmationStatus.AWAITING_ECHO


def test_sent_is_awaiting_echo_not_diverged() -> None:
    """A write on the wire is still in flight, not a failure."""
    status = fold_task_confirmation(
        _SCAN_ON,
        TaskStatus.COMPLETED,
        _view(reported={"tagctl": {"scan_en": False}}, sync={"tagctl": {"scan_en": SyncStatus.SENT}}),
    )
    assert status is ConfirmationStatus.AWAITING_ECHO


def test_offline_sync_state_is_queued_offline() -> None:
    status = fold_task_confirmation(
        _SCAN_ON,
        TaskStatus.COMPLETED,
        _view(reported={}, sync={"tagctl": {"scan_en": SyncStatus.OFFLINE}}),
    )
    assert status is ConfirmationStatus.QUEUED_OFFLINE


def test_an_unechoed_write_is_awaiting_echo_not_diverged() -> None:
    """A write still being delivered is in transit, not a failed fleet command.

    The gateway is sending this value on every poll. Reporting it as a failure
    would tell an operator their bulk command had failed on a device the
    gateway is actively delivering to — and the state carries no verdict:
    it means the device has not said the value back yet.
    """
    status = fold_task_confirmation(
        _SCAN_ON,
        TaskStatus.COMPLETED,
        _view(reported={"tagctl": {"scan_en": False}}, sync={"tagctl": {"scan_en": SyncStatus.PENDING}}),
    )
    assert status is ConfirmationStatus.AWAITING_ECHO


def test_sync_error_is_diverged() -> None:
    status = fold_task_confirmation(
        _SCAN_ON,
        TaskStatus.COMPLETED,
        _view(reported={}, sync={"tagctl": {"scan_en": SyncStatus.ERROR}}),
    )
    assert status is ConfirmationStatus.DIVERGED


def test_diverged_outranks_offline_when_both_present() -> None:
    """A device needing operator action is more actionable than one merely offline."""
    status = fold_task_confirmation(
        {"tagctl": {"scan_en": True}, NODE_SET: {"coprocAnt": 1}},
        TaskStatus.COMPLETED,
        _view(
            reported={},
            sync={"tagctl": {"scan_en": SyncStatus.OFFLINE}, NODE_SET: {"coprocAnt": SyncStatus.ERROR}},
        ),
    )
    assert status is ConfirmationStatus.DIVERGED


def test_multi_property_confirms_only_when_all_match() -> None:
    commanded = {"tagctl": {"scan_en": True}, NODE_SET: {"coprocAnt": 1}}
    partial = fold_task_confirmation(
        commanded,
        TaskStatus.COMPLETED,
        _view(reported={"tagctl": {"scan_en": True}, NODE_SET: {"coprocAnt": 0}}),
    )
    assert partial is ConfirmationStatus.AWAITING_ECHO

    complete = fold_task_confirmation(
        commanded,
        TaskStatus.COMPLETED,
        _view(reported={"tagctl": {"scan_en": True}, NODE_SET: {"coprocAnt": 1}}),
    )
    assert complete is ConfirmationStatus.CONFIRMED


def test_failed_dispatch_is_not_dispatched() -> None:
    for task_status in (TaskStatus.FAILED, TaskStatus.SKIPPED, TaskStatus.CANCELLED):
        assert fold_task_confirmation(_SCAN_ON, task_status, _view()) is ConfirmationStatus.NOT_DISPATCHED, task_status


def test_in_flight_task_is_awaiting_echo() -> None:
    for task_status in (TaskStatus.PENDING, TaskStatus.IN_PROGRESS):
        assert fold_task_confirmation(_SCAN_ON, task_status, _view()) is ConfirmationStatus.AWAITING_ECHO, task_status


def test_unknown_device_is_awaiting_never_confirmed() -> None:
    assert fold_task_confirmation(_SCAN_ON, TaskStatus.COMPLETED, None) is ConfirmationStatus.AWAITING_ECHO


def test_mode_job_without_property_batch_trusts_task_status() -> None:
    """Mode jobs store no property batch; dispatch success is all there is."""
    assert fold_task_confirmation(None, TaskStatus.COMPLETED, _view()) is ConfirmationStatus.CONFIRMED
    assert fold_task_confirmation({}, TaskStatus.COMPLETED, None) is ConfirmationStatus.CONFIRMED


# ---------------------------------------------------------------------------
# Job-level fold
# ---------------------------------------------------------------------------


def test_phase_dispatching_while_a_task_is_pending() -> None:
    result = fold_job_confirmation(
        {"a": ConfirmationStatus.CONFIRMED, "b": ConfirmationStatus.AWAITING_ECHO},
        {"a": TaskStatus.COMPLETED, "b": TaskStatus.PENDING},
    )
    assert result.phase is ConfirmationPhase.DISPATCHING


def test_phase_confirming_when_all_accepted_and_echo_outstanding() -> None:
    result = fold_job_confirmation(
        {"a": ConfirmationStatus.CONFIRMED, "b": ConfirmationStatus.AWAITING_ECHO},
        {"a": TaskStatus.COMPLETED, "b": TaskStatus.COMPLETED},
    )
    assert result.phase is ConfirmationPhase.CONFIRMING
    assert (result.confirmed_count, result.awaiting_count) == (1, 1)


def test_phase_confirmed_when_every_target_echoed() -> None:
    result = fold_job_confirmation(
        {"a": ConfirmationStatus.CONFIRMED, "b": ConfirmationStatus.CONFIRMED},
        {"a": TaskStatus.COMPLETED, "b": TaskStatus.COMPLETED},
    )
    assert result.phase is ConfirmationPhase.CONFIRMED
    assert result.confirmed_count == 2


def test_queued_offline_is_terminal_partial_not_confirming() -> None:
    """An offline device cannot confirm until reconnect — it must not pin the UI."""
    result = fold_job_confirmation(
        {"a": ConfirmationStatus.CONFIRMED, "b": ConfirmationStatus.QUEUED_OFFLINE},
        {"a": TaskStatus.COMPLETED, "b": TaskStatus.COMPLETED},
    )
    assert result.phase is ConfirmationPhase.PARTIAL_CONFIRMED
    assert result.queued_offline_count == 1


def test_diverged_target_yields_partial_confirmed() -> None:
    result = fold_job_confirmation(
        {"a": ConfirmationStatus.DIVERGED},
        {"a": TaskStatus.COMPLETED},
    )
    assert result.phase is ConfirmationPhase.PARTIAL_CONFIRMED
    assert result.diverged_count == 1


def test_failed_dispatch_yields_partial_confirmed() -> None:
    result = fold_job_confirmation(
        {"a": ConfirmationStatus.CONFIRMED, "b": ConfirmationStatus.NOT_DISPATCHED},
        {"a": TaskStatus.COMPLETED, "b": TaskStatus.FAILED},
    )
    assert result.phase is ConfirmationPhase.PARTIAL_CONFIRMED
    assert result.confirmed_count == 1


def test_empty_job_is_confirmed_not_stuck() -> None:
    result = fold_job_confirmation({}, {})
    assert result.phase is ConfirmationPhase.CONFIRMED
    assert result.confirmed_count == 0


# ---------------------------------------------------------------------------
# The confirmation window — the job's stop condition is a clock, not a state
# ---------------------------------------------------------------------------


def test_still_confirming_inside_the_window() -> None:
    result = fold_job_confirmation(
        {"a": ConfirmationStatus.CONFIRMED, "b": ConfirmationStatus.AWAITING_ECHO},
        {"a": TaskStatus.COMPLETED, "b": TaskStatus.COMPLETED},
        seconds_since_dispatch=CONFIRMATION_WINDOW_SEC - 1,
    )
    assert result.phase is ConfirmationPhase.CONFIRMING


def test_window_close_ends_confirming_with_a_partial_verdict() -> None:
    """A device that never echoes must not hold the job open forever.

    No sync state ever leaves the awaiting bucket on its own, so nothing but
    elapsed time can end the phase.
    """
    result = fold_job_confirmation(
        {"a": ConfirmationStatus.CONFIRMED, "b": ConfirmationStatus.AWAITING_ECHO},
        {"a": TaskStatus.COMPLETED, "b": TaskStatus.COMPLETED},
        seconds_since_dispatch=CONFIRMATION_WINDOW_SEC,
    )
    assert result.phase is ConfirmationPhase.PARTIAL_CONFIRMED
    assert (result.confirmed_count, result.awaiting_count) == (1, 1)


def test_window_close_still_reports_confirmed_when_everyone_echoed() -> None:
    """The deadline only breaks the wait; it never downgrades a clean result."""
    result = fold_job_confirmation(
        {"a": ConfirmationStatus.CONFIRMED, "b": ConfirmationStatus.CONFIRMED},
        {"a": TaskStatus.COMPLETED, "b": TaskStatus.COMPLETED},
        seconds_since_dispatch=CONFIRMATION_WINDOW_SEC * 10,
    )
    assert result.phase is ConfirmationPhase.CONFIRMED


def test_window_does_not_apply_while_dispatch_is_still_running() -> None:
    """Dispatching outranks the clock — the last device has not been asked yet."""
    result = fold_job_confirmation(
        {"a": ConfirmationStatus.AWAITING_ECHO, "b": ConfirmationStatus.AWAITING_ECHO},
        {"a": TaskStatus.COMPLETED, "b": TaskStatus.IN_PROGRESS},
        seconds_since_dispatch=CONFIRMATION_WINDOW_SEC * 10,
    )
    assert result.phase is ConfirmationPhase.DISPATCHING


def test_unreachable_node_reaches_a_verdict_instead_of_hanging() -> None:
    """A bulk job over an unreachable node terminates.

    The node has not echoed the value (still converging, not diverged), so the
    job reports "1 confirmed, 1 still converging" once the window closes and
    hands the node off to its own sync indicator, rather than spinning.
    """
    unreachable = fold_task_confirmation(
        _SCAN_ON,
        TaskStatus.COMPLETED,
        _view(reported={"tagctl": {"scan_en": False}}, sync={"tagctl": {"scan_en": SyncStatus.PENDING}}),
    )
    reached = fold_task_confirmation(
        _SCAN_ON,
        TaskStatus.COMPLETED,
        _view(reported={"tagctl": {"scan_en": True}}, sync={"tagctl": {"scan_en": SyncStatus.SYNCED}}),
    )

    result = fold_job_confirmation(
        {"a": reached, "b": unreachable},
        {"a": TaskStatus.COMPLETED, "b": TaskStatus.COMPLETED},
        seconds_since_dispatch=CONFIRMATION_WINDOW_SEC + 60,
    )

    assert result.phase is ConfirmationPhase.PARTIAL_CONFIRMED
    assert result.confirmed_count == 1
    assert result.awaiting_count == 1
    assert result.diverged_count == 0
