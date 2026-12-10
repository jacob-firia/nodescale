# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The deadline that stops a readability hold becoming permanent.

The guard makes the orchestrator patient with a device it cannot read. Patience
without a deadline is how a rollout with one dead node stays ``active`` forever
— and an ``active`` row is what startup reloads, so the rollout is rebuilt on
every deploy and never finishes.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from unittest.mock import Mock

import pytest

from src.core.firmware.error_codes import CONNECTIVITY_CAUSED_CODES, FirmwareErrorCode
from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    ProcessorState,
    ProcessorStatus,
    RolloutState,
    RolloutStatus,
    StageState,
)
from src.core.firmware.use_cases.rollout_orchestration import _check_unreadable_holds
from src.core.shared.clock import now

pytestmark = pytest.mark.unit

NODE = "node-1"


def _rollout(
    *,
    status: ProcessorStatus = ProcessorStatus.PENDING,
    held_for_sec: float | None = None,
    stall_timeout_sec: int = 1800,
) -> RolloutState:
    proc = ProcessorState(processor="coproc", target_version="1.0", status=status)
    if held_for_sec is not None:
        proc.awaiting_read_since = now() - timedelta(seconds=held_for_sec)
    device = DeviceRolloutState(
        node_id=NODE,
        stage_number=0,
        processors={"coproc": proc},
    )
    return RolloutState(
        rollout_id="r-1",
        node_ids=[NODE],
        firmware_targets={"coproc": "1.0"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        scheduled_for=None,
        status=RolloutStatus.ACTIVE,
        devices={NODE: device},
        stages=[StageState(stage_number=0, target_percentage=100, device_ids=[NODE])],
        created_at=now(),
        last_update_at=now(),
        stall_timeout_sec=stall_timeout_sec,
    )


def _proc(rollout: RolloutState) -> ProcessorState:
    return rollout.devices[NODE].processors["coproc"]


def _run(rollout: RolloutState, event_log: Any = None) -> None:
    _check_unreadable_holds(rollout, rollout.devices[NODE], event_log=event_log)


def test_a_hold_inside_the_window_is_left_alone() -> None:
    rollout = _rollout(held_for_sec=1799)
    _run(rollout)

    assert _proc(rollout).status is ProcessorStatus.PENDING
    assert _proc(rollout).awaiting_read_since is not None


def test_a_hold_past_the_window_is_terminalized() -> None:
    rollout = _rollout(held_for_sec=1801)
    event_log = Mock()

    _run(rollout, event_log)

    proc = _proc(rollout)
    assert proc.status is ProcessorStatus.TIMED_OUT
    assert proc.error_code == FirmwareErrorCode.DEVICE_UNREACHABLE.value
    assert proc.failure_type == "non_retryable", "another attempt would meet the same silence"
    assert proc.awaiting_read_since is None
    assert "never triggered" in (proc.error_message or "")

    details = event_log.record.call_args.kwargs["details"]
    assert details["timeout_type"] == "awaiting_read"
    assert details["device_id"] == NODE
    assert details["limit_sec"] == 1800


def test_the_deadline_is_the_rollouts_own_stall_timeout() -> None:
    """No separate knob — the deadline is the stall timeout.

    An operator who shortened the window at create time gets the shorter one.
    """
    short = _rollout(held_for_sec=400, stall_timeout_sec=300)
    _run(short)
    assert _proc(short).status is ProcessorStatus.TIMED_OUT

    long = _rollout(held_for_sec=400, stall_timeout_sec=3600)
    _run(long)
    assert _proc(long).status is ProcessorStatus.PENDING


def test_a_device_that_was_never_held_is_untouched() -> None:
    rollout = _rollout(held_for_sec=None)
    _run(rollout)
    assert _proc(rollout).status is ProcessorStatus.PENDING


@pytest.mark.parametrize(
    "status",
    [ProcessorStatus.IN_PROGRESS, ProcessorStatus.COMPLETED, ProcessorStatus.FAILED, ProcessorStatus.SKIPPED],
)
def test_only_pending_processors_are_subject_to_the_hold_deadline(status: ProcessorStatus) -> None:
    """A running processor has its own timeout machinery; do not double-judge it."""
    rollout = _rollout(status=status, held_for_sec=99999)
    _run(rollout)
    assert _proc(rollout).status is status


def test_the_verdict_still_allows_a_returning_node_to_be_recovered() -> None:
    """Non-retryable is not unrecoverable.

    The rejoin observer requeues processors whose failure was connectivity-caused,
    so a node that comes back after the deadline is not stranded at the verdict
    while the rollout is still running.
    """
    rollout = _rollout(held_for_sec=1801)
    _run(rollout)
    assert _proc(rollout).error_code in CONNECTIVITY_CAUSED_CODES


def test_the_device_reaches_a_terminal_rollup_so_the_rollout_can_finish() -> None:
    """The point of the phase: the rollout stops being 'active' and stops reloading."""
    rollout = _rollout(held_for_sec=1801)
    assert rollout.devices[NODE].overall_status is ProcessorStatus.PENDING

    _run(rollout)

    assert rollout.devices[NODE].overall_status is ProcessorStatus.FAILED
