# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Arm-barrier rules for the main SoC's (main) download-then-commit."""

from datetime import timedelta

import pytest

from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    MainPhase,
    ProcessorState,
    ProcessorStatus,
    RolloutState,
    RolloutStatus,
    StageState,
)
from src.core.firmware.use_cases.rollout_orchestration import (
    _arm_barrier_satisfied,
    _is_self_armable,
)
from src.core.shared.clock import TestClock, now, reset_clock, set_clock


@pytest.fixture(autouse=True)
def frozen_clock() -> TestClock:
    clock = TestClock()
    set_clock(clock)
    yield clock
    reset_clock()


def _main(status: ProcessorStatus, main_phase: MainPhase | None = None, **kw) -> ProcessorState:
    return ProcessorState(processor="main", target_version="1.5", status=status, main_phase=main_phase, **kw)


def _rollout(
    procs: dict[str, ProcessorState],
    *,
    arm_timeout_sec: int = 600,
    started_at_offset_sec: float = 0.0,
    max_retries: int = 3,
) -> tuple[RolloutState, StageState]:
    devices = {
        wp: DeviceRolloutState(node_id=wp, stage_number=0, processors={p.processor: p}, max_retries=max_retries)
        for wp, p in procs.items()
    }
    stage = StageState(
        stage_number=0,
        target_percentage=100,
        device_ids=set(procs.keys()),
        started_at=now() - timedelta(seconds=started_at_offset_sec),
    )
    rollout = RolloutState(
        rollout_id="r1",
        node_ids=list(procs.keys()),
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        scheduled_for=None,
        max_retries=max_retries,
        max_concurrent=10,
        arm_timeout_sec=arm_timeout_sec,
        status=RolloutStatus.ACTIVE,
        devices=devices,
        stages=[stage],
        created_at=now(),
        last_update_at=now(),
        current_stage=0,
    )
    return rollout, stage


# --- _is_self_armable ------------------------------------------------------


def test_armable_skipped_is_false() -> None:
    assert _is_self_armable(_main(ProcessorStatus.SKIPPED), max_retries=3) is False


def test_armable_failed_nonretryable_is_false() -> None:
    proc = _main(ProcessorStatus.FAILED)
    proc.failure_type = "non_retryable"
    assert _is_self_armable(proc, max_retries=3) is False


def test_armable_failed_retryable_with_budget_is_true() -> None:
    proc = _main(ProcessorStatus.FAILED)
    proc.failure_type = "retryable"
    proc.retry_count = 1
    assert _is_self_armable(proc, max_retries=3) is True


def test_armable_in_progress_is_true() -> None:
    assert _is_self_armable(_main(ProcessorStatus.IN_PROGRESS, MainPhase.DOWNLOADING), max_retries=3) is True


# --- _arm_barrier_satisfied ------------------------------------------------


def test_barrier_satisfied_when_all_armed() -> None:
    rollout, stage = _rollout(
        {
            "wp1": _main(ProcessorStatus.IN_PROGRESS, MainPhase.ARMED),
            "wp2": _main(ProcessorStatus.IN_PROGRESS, MainPhase.ARMED),
        }
    )
    assert _arm_barrier_satisfied(rollout, stage) is True


def test_barrier_not_satisfied_with_a_downloader() -> None:
    rollout, stage = _rollout(
        {
            "wp1": _main(ProcessorStatus.IN_PROGRESS, MainPhase.ARMED),
            "wp2": _main(ProcessorStatus.IN_PROGRESS, MainPhase.DOWNLOADING),
        }
    )
    assert _arm_barrier_satisfied(rollout, stage) is False


def test_barrier_released_by_timeout() -> None:
    rollout, stage = _rollout(
        {
            "wp1": _main(ProcessorStatus.IN_PROGRESS, MainPhase.ARMED),
            "wp2": _main(ProcessorStatus.IN_PROGRESS, MainPhase.DOWNLOADING),
        },
        arm_timeout_sec=600,
        started_at_offset_sec=601,
    )
    assert _arm_barrier_satisfied(rollout, stage) is True


def test_dead_node_excluded_from_denominator() -> None:
    """A terminally-failed node must not hold the barrier open; the rest being
    armed satisfies it."""
    dead = _main(ProcessorStatus.FAILED)
    dead.failure_type = "non_retryable"
    rollout, stage = _rollout(
        {
            "wp1": _main(ProcessorStatus.IN_PROGRESS, MainPhase.ARMED),
            "wp2": dead,
        }
    )
    assert _arm_barrier_satisfied(rollout, stage) is True


def test_completed_counts_as_past_download() -> None:
    """An old-firmware node that applied eagerly (COMPLETED) counts as past the
    download barrier."""
    rollout, stage = _rollout(
        {
            "wp1": _main(ProcessorStatus.IN_PROGRESS, MainPhase.ARMED),
            "wp2": _main(ProcessorStatus.COMPLETED),
        }
    )
    assert _arm_barrier_satisfied(rollout, stage) is True


def test_coproc_only_stage_returns_false() -> None:
    """No armable main (coproc-only stage) → barrier returns False so the commit
    phase is skipped entirely."""
    coproc = ProcessorState(processor="coproc", target_version="3.0", status=ProcessorStatus.IN_PROGRESS)
    rollout, stage = _rollout({"wp1": coproc})
    assert _arm_barrier_satisfied(rollout, stage) is False
