# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Reboot-grace and next_retry_at handling in orchestration."""

from datetime import timedelta
from typing import Any
from unittest.mock import Mock

import pytest

from src.core.firmware.error_codes import FirmwareErrorCode
from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    MainPhase,
    ProcessorState,
    ProcessorStatus,
    RolloutState,
    RolloutStatus,
    StageState,
)
from src.core.firmware.use_cases.node_adapter import NodeSnapshot
from src.core.firmware.use_cases.rollout_constants import REBOOT_GRACE_SEC
from src.core.firmware.use_cases.rollout_orchestration import (
    _check_processor_timeouts,
    _maybe_enter_reboot_grace,
    _set_next_retry_at,
)
from src.core.shared.clock import TestClock, now, reset_clock, set_clock
from src.mesh.features_desc import NODE_SET


def _make_rollout_with_proc(proc: ProcessorState, *, max_retries: int = 3) -> tuple[RolloutState, DeviceRolloutState]:
    device = DeviceRolloutState(
        node_id="wp1",
        stage_number=0,
        processors={proc.processor: proc},
        max_retries=max_retries,
    )
    rollout = RolloutState(
        rollout_id="r1",
        node_ids=["wp1"],
        firmware_targets={proc.processor: proc.target_version},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        scheduled_for=None,
        trigger_timeout_sec=30,
        stall_timeout_sec=1800,
        max_retries=max_retries,
        max_concurrent=10,
        soak_time_minutes=0,
        min_success_rate=None,
        status=RolloutStatus.ACTIVE,
        devices={"wp1": device},
        stages=[StageState(stage_number=0, target_percentage=100, device_ids={"wp1"})],
        created_at=now(),
        last_update_at=now(),
        current_stage=0,
    )
    return rollout, device


@pytest.fixture(autouse=True)
def frozen_clock():
    clock = TestClock()
    set_clock(clock)
    yield clock
    reset_clock()


@pytest.mark.unit
def test_grace_window_suppresses_stall_timeout(frozen_clock: TestClock) -> None:
    proc = ProcessorState(
        processor="main",
        target_version="1.5",
        status=ProcessorStatus.IN_PROGRESS,
        is_rebooting=True,
        reboot_grace_entered_at=now(),
        last_progress_at=now() - timedelta(seconds=999999),  # would normally stall
    )
    rollout, device = _make_rollout_with_proc(proc)

    frozen_clock.advance(REBOOT_GRACE_SEC - 1)  # still inside grace
    _check_processor_timeouts(rollout, device, auto_retry_enabled=True, auto_retry_delay_sec=300)

    assert proc.status == ProcessorStatus.IN_PROGRESS
    assert proc.is_rebooting is True


@pytest.mark.unit
def test_grace_cap_exceeded_fails_retryable_with_next_retry_at(frozen_clock: TestClock) -> None:
    proc = ProcessorState(
        processor="main",
        target_version="1.5",
        status=ProcessorStatus.IN_PROGRESS,
        is_rebooting=True,
        reboot_grace_entered_at=now(),
    )
    rollout, device = _make_rollout_with_proc(proc)

    frozen_clock.advance(REBOOT_GRACE_SEC + 1)  # grace elapsed
    _check_processor_timeouts(rollout, device, auto_retry_enabled=True, auto_retry_delay_sec=300)

    assert proc.status == ProcessorStatus.TIMED_OUT
    assert proc.failure_type == "retryable"
    assert proc.error_code == FirmwareErrorCode.TIMEOUT_STALL.value
    assert proc.is_rebooting is False
    assert proc.next_retry_at == proc.completed_at + timedelta(seconds=300)


@pytest.mark.unit
def test_normal_stall_timeout_sets_next_retry_at() -> None:
    proc = ProcessorState(
        processor="main",
        target_version="1.5",
        status=ProcessorStatus.IN_PROGRESS,
        started_at=now(),
        last_progress_at=now() - timedelta(seconds=2000),  # > stall_timeout 1800
    )
    rollout, device = _make_rollout_with_proc(proc)

    _check_processor_timeouts(rollout, device, auto_retry_enabled=True, auto_retry_delay_sec=300)

    assert proc.status == ProcessorStatus.TIMED_OUT
    assert proc.next_retry_at == proc.completed_at + timedelta(seconds=300)


@pytest.mark.unit
def test_set_next_retry_at_none_when_auto_retry_disabled() -> None:
    proc = ProcessorState(
        processor="main",
        target_version="1.5",
        status=ProcessorStatus.TIMED_OUT,
        failure_type="retryable",
        retry_count=0,
    )
    rollout, _device = _make_rollout_with_proc(proc)
    _set_next_retry_at(proc, rollout, auto_retry_enabled=False, auto_retry_delay_sec=300)
    assert proc.next_retry_at is None


@pytest.mark.unit
def test_set_next_retry_at_none_when_budget_exhausted() -> None:
    proc = ProcessorState(
        processor="main",
        target_version="1.5",
        status=ProcessorStatus.TIMED_OUT,
        failure_type="retryable",
        retry_count=3,
    )
    rollout, _device = _make_rollout_with_proc(proc, max_retries=3)
    _set_next_retry_at(proc, rollout, auto_retry_enabled=True, auto_retry_delay_sec=300)
    assert proc.next_retry_at is None


def _offline() -> NodeSnapshot:
    return NodeSnapshot(node_id="wp1", device_id="wp1", online=False)


@pytest.mark.unit
def test_main_armed_offline_does_not_enter_grace() -> None:
    """An armed (holding) main that flaps offline must NOT enter reboot grace —
    it isn't rebooting, and grace would wrongly suppress its stall timeout."""
    proc = ProcessorState(
        processor="main",
        target_version="1.5",
        status=ProcessorStatus.IN_PROGRESS,
        main_phase=MainPhase.ARMED,
        progress_percent=100,
        target_acked=True,
    )
    rollout, device = _make_rollout_with_proc(proc)

    _maybe_enter_reboot_grace(rollout, device, _offline())

    assert proc.is_rebooting is False


@pytest.mark.unit
def test_main_committing_offline_enters_grace() -> None:
    """A committing main that goes offline IS rebooting → enters grace."""
    proc = ProcessorState(
        processor="main",
        target_version="1.5",
        status=ProcessorStatus.IN_PROGRESS,
        main_phase=MainPhase.COMMITTING,
        progress_percent=100,
        target_acked=True,
    )
    rollout, device = _make_rollout_with_proc(proc)

    _maybe_enter_reboot_grace(rollout, device, _offline())

    assert proc.is_rebooting is True


@pytest.mark.unit
def test_coproc_offline_still_enters_grace() -> None:
    """coproc applies eagerly (no main_phase) and keeps the ack/high-progress grace
    condition unchanged."""
    proc = ProcessorState(
        processor="coproc",
        target_version="3.0",
        status=ProcessorStatus.IN_PROGRESS,
        progress_percent=90,
        target_acked=True,
    )
    rollout, device = _make_rollout_with_proc(proc)

    _maybe_enter_reboot_grace(rollout, device, _offline())

    assert proc.is_rebooting is True


@pytest.mark.asyncio
async def test_reboot_cycle_completes_not_failed(
    coordinator: Any,
    mock_node_service: Any,
) -> None:
    """Committing → offline (grace) → return-with-target
    → COMPLETED. Under download-then-commit a main only reboots while COMMITTING."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_state = coordinator._active_rollouts[result["rollout_id"]]
    device = rollout_state.devices["wp1"]
    proc = device.processors["main"]
    proc.status = ProcessorStatus.IN_PROGRESS
    proc.target_acked = True
    proc.progress_percent = 100
    proc.main_phase = MainPhase.COMMITTING  # commit sent, node rebooting to apply
    proc.last_progress_at = now() - timedelta(seconds=999999)

    # Tick 1: device offline → enters grace, NOT timed out.
    mock_node_service.get_node_by_id = Mock(
        return_value=NodeSnapshot(node_id="wp1", device_id="wp1", online=False)
    )
    await coordinator._process_rollouts()
    assert proc.is_rebooting is True
    assert proc.status == ProcessorStatus.IN_PROGRESS

    # Tick 2: device back online reporting the target version.
    mock_node_service.get_node_by_id = Mock(
        return_value=NodeSnapshot(node_id="wp1", device_id="wp1", online=True)
    )
    coordinator._node_registry.get_or_create("wp1").merge_feature_data(
        NODE_SET, {"fwMainCur": 1.5, "fwMainSet": 1.5, "fwMainPct": 100}
    )
    await coordinator._process_rollouts()

    assert proc.status == ProcessorStatus.COMPLETED
    assert proc.is_rebooting is False
