# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for RolloutState.awaiting_approval / holding_since."""

from datetime import UTC, datetime

from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    ProcessorState,
    ProcessorStatus,
    RolloutState,
    RolloutStatus,
    StageState,
)

CREATED = datetime(2026, 8, 17, 16, 34, 16, tzinfo=UTC)
CANARY_DONE = datetime(2026, 8, 17, 16, 39, 9, tzinfo=UTC)
STAGE_DONE = datetime(2026, 8, 17, 16, 39, 14, tzinfo=UTC)


def _device(
    node_id: str,
    stage_number: int,
    status: ProcessorStatus,
    completed_at: datetime | None = None,
) -> DeviceRolloutState:
    return DeviceRolloutState(
        node_id=node_id,
        stage_number=stage_number,
        processors={
            "main": ProcessorState(
                processor="main",
                target_version="5.9",
                status=status,
                completed_at=completed_at,
            ),
        },
    )


def _two_stage_rollout(
    *,
    canary_status: ProcessorStatus = ProcessorStatus.COMPLETED,
    canary_completed_at: datetime | None = CANARY_DONE,
    stage_completed_at: datetime | None = None,
    status: RolloutStatus = RolloutStatus.ACTIVE,
    current_stage: int = 0,
) -> RolloutState:
    """A 5%/100% rollout whose canary stage has (by default) finished."""
    devices = {
        "canary": _device("canary", 0, canary_status, canary_completed_at),
        "rest": _device("rest", 1, ProcessorStatus.PENDING),
    }
    stages = [
        StageState(
            stage_number=0,
            target_percentage=5,
            device_ids={"canary"},
            completed_at=stage_completed_at,
        ),
        StageState(stage_number=1, target_percentage=100, device_ids={"rest"}),
    ]
    return RolloutState(
        rollout_id="rollout-site-a",
        node_ids=["canary", "rest"],
        firmware_targets={"main": "5.9"},
        stage_percentages=[5, 100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        scheduled_for=None,
        status=status,
        devices=devices,
        stages=stages,
        created_at=CREATED,
        last_update_at=CREATED,
        current_stage=current_stage,
    )


class TestAwaitingApproval:
    def test_true_once_the_canary_stage_is_terminal(self) -> None:
        rollout = _two_stage_rollout()
        assert rollout.awaiting_approval is True

    def test_false_while_the_canary_is_still_updating(self) -> None:
        rollout = _two_stage_rollout(canary_status=ProcessorStatus.IN_PROGRESS, canary_completed_at=None)
        assert rollout.awaiting_approval is False

    def test_false_on_the_last_stage(self) -> None:
        rollout = _two_stage_rollout(current_stage=1)
        assert rollout.awaiting_approval is False

    def test_false_when_paused(self) -> None:
        rollout = _two_stage_rollout(status=RolloutStatus.PAUSED)
        assert rollout.awaiting_approval is False

    def test_false_with_no_stages(self) -> None:
        rollout = _two_stage_rollout()
        rollout.stages = []
        assert rollout.awaiting_approval is False
        assert rollout.holding_since is None

    def test_a_failed_canary_still_holds_the_gate(self) -> None:
        """A failed stage is terminal, so the gate still needs a human decision."""
        rollout = _two_stage_rollout(canary_status=ProcessorStatus.FAILED, canary_completed_at=CANARY_DONE)
        rollout.devices["canary"].processors["main"].failure_type = "non_retryable"
        assert rollout.awaiting_approval is True


class TestHoldingSince:
    def test_uses_the_stage_completion_time_when_recorded(self) -> None:
        rollout = _two_stage_rollout(stage_completed_at=STAGE_DONE)
        assert rollout.holding_since == STAGE_DONE

    def test_falls_back_to_the_devices_completion_time(self) -> None:
        rollout = _two_stage_rollout(stage_completed_at=None)
        assert rollout.holding_since == CANARY_DONE

    def test_none_when_not_holding(self) -> None:
        rollout = _two_stage_rollout(canary_status=ProcessorStatus.IN_PROGRESS, canary_completed_at=None)
        assert rollout.holding_since is None
