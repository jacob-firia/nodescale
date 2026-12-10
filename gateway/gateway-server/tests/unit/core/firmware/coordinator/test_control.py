# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for rollout control operations."""

from typing import Any

import pytest

from src.core.firmware.firmware_state import ProcessorStatus, RolloutStatus
from src.core.shared.clock import now


@pytest.mark.asyncio
async def test_operator_retry_resets_budget_and_clears_reboot_fields(coordinator: Any) -> None:
    """retry_failed_devices RESETS retry_count to 0 (fresh start) and clears the
    reboot/retry fields, so a subsequent auto-retry is not refused."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    proc = coordinator._active_rollouts[rollout_id].devices["wp1"].processors["main"]
    proc.status = ProcessorStatus.TIMED_OUT
    proc.retry_count = 3
    proc.is_rebooting = True
    proc.reboot_grace_entered_at = now()
    proc.next_retry_at = now()

    await coordinator.retry_failed_devices(rollout_id)

    assert proc.status == ProcessorStatus.PENDING
    assert proc.retry_count == 0  # reset, not incremented
    assert proc.is_rebooting is False
    assert proc.reboot_grace_entered_at is None
    assert proc.next_retry_at is None


@pytest.mark.asyncio
async def test_pause_rollout(coordinator: Any) -> None:
    """Test pausing an active rollout."""
    # Create rollout
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]

    # Pause rollout
    result = await coordinator.pause_rollout(rollout_id)

    assert result["status"] == "success"
    rollout_state = coordinator._active_rollouts[rollout_id]
    assert rollout_state.status == RolloutStatus.PAUSED


@pytest.mark.asyncio
async def test_resume_rollout(coordinator: Any) -> None:
    """Test resuming a paused rollout."""
    # Create and pause rollout
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    await coordinator.pause_rollout(rollout_id)

    # Resume rollout
    result = await coordinator.resume_rollout(rollout_id)

    assert result["status"] == "success"
    rollout_state = coordinator._active_rollouts[rollout_id]
    assert rollout_state.status == RolloutStatus.ACTIVE


@pytest.mark.asyncio
async def test_cancel_rollout(coordinator: Any) -> None:
    """Test cancelling a rollout."""
    # Create rollout
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]

    # Cancel rollout
    result = await coordinator.cancel_rollout(rollout_id)

    assert result["status"] == "success"
    assert rollout_id not in coordinator._active_rollouts
    entry = coordinator._history_ring.get_by_id(rollout_id)
    assert entry is not None
    assert entry.status == "cancelled"


@pytest.mark.asyncio
async def test_approve_next_stage(coordinator: Any) -> None:
    """Test approving the next stage in a rollout."""
    # Create rollout with multiple stages
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[50, 100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]

    # Complete all devices in stage 0
    # Note: All processors must reach terminal state (COMPLETED or SKIPPED)
    for device_id in rollout_state.stages[0].device_ids:
        device = rollout_state.devices[device_id]
        # main should be completed, coproc should already be SKIPPED
        device.processors["main"].status = ProcessorStatus.COMPLETED
        # Verify other processor is skipped
        assert device.processors["coproc"].status == ProcessorStatus.SKIPPED

    # Approve next stage
    result = await coordinator.approve_next_stage(rollout_id)

    assert result["status"] == "success"
    assert rollout_state.current_stage == 1
    assert rollout_state.stages[1].approved_at is not None


async def _rollout_held_at_first_gate(coordinator: Any) -> str:
    """Create a 2-stage rollout and drive stage 0 to completion."""
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[50, 100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    for device_id in rollout_state.stages[0].device_ids:
        rollout_state.devices[device_id].processors["main"].status = ProcessorStatus.COMPLETED
    return str(rollout_id)


@pytest.mark.asyncio
async def test_approve_next_stage_records_the_approval(coordinator: Any, mock_db_session: Any) -> None:
    """The released stage is written to the rollout record, not just memory.

    Device state cannot express "a human said yes", so without this write a
    restart has no way to tell an approved gate from an unapproved one.
    """
    rollout_id = await _rollout_held_at_first_gate(coordinator)

    result = await coordinator.approve_next_stage(rollout_id)

    assert result["status"] == "success"
    db_rollout = mock_db_session.query().filter_by(rollout_id=rollout_id).first()
    assert db_rollout.approved_stage == 1


@pytest.mark.asyncio
async def test_approve_next_stage_refuses_when_the_approval_cannot_be_recorded(
    coordinator: Any, mock_db_session: Any
) -> None:
    """An approval that cannot be persisted does not release the stage.

    Advancing in memory only would leave the rollout running a stage that a
    restart would then hold again — worse, it would report success for a
    release nothing remembers.
    """
    rollout_id = await _rollout_held_at_first_gate(coordinator)
    mock_db_session.commit.side_effect = RuntimeError("disk full")

    result = await coordinator.approve_next_stage(rollout_id)

    assert result["status"] == "error"
    assert coordinator._active_rollouts[rollout_id].current_stage == 0
    assert mock_db_session.rollback.called


@pytest.mark.asyncio
async def test_stage_clock_is_written_once_not_every_tick(coordinator: Any, mock_db_session: Any) -> None:
    """The orchestration tick only writes when the stage clock actually moves.

    The loop runs every 5 seconds; persisting the clock unconditionally would
    turn a parked rollout into a steady stream of writes to the gateway's SD
    card for state that is not changing.
    """
    rollout_id = await _rollout_held_at_first_gate(coordinator)

    await coordinator._process_rollouts()
    writes_after_first_tick = mock_db_session.commit.call_count
    assert coordinator._persisted_stage_timestamps[rollout_id][0]["completed_at"] is not None

    await coordinator._process_rollouts()

    assert mock_db_session.commit.call_count == writes_after_first_tick


@pytest.mark.asyncio
async def test_auto_advance_records_the_stage_it_released(coordinator: Any, mock_db_session: Any) -> None:
    """Auto-advance is recorded exactly like an operator approval.

    A rebuild cannot tell the two apart and should not have to: both mean the
    stage was authorized, so both bound where a restart may resume.
    """
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[50, 100],
        auto_advance_stages=True,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    for device_id in rollout_state.stages[0].device_ids:
        rollout_state.devices[device_id].processors["main"].status = ProcessorStatus.COMPLETED

    await coordinator._process_rollouts()

    assert rollout_state.current_stage == 1
    db_rollout = mock_db_session.query().filter_by(rollout_id=rollout_id).first()
    assert db_rollout.approved_stage == 1


@pytest.mark.asyncio
async def test_approve_next_stage_fails_if_current_not_complete(coordinator: Any) -> None:
    """Test that approving next stage fails if current stage not complete."""
    # Create rollout
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[50, 100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]

    # Try to approve next stage (stage 0 not complete)
    result = await coordinator.approve_next_stage(rollout_id)

    assert result["status"] == "error"
    assert "not complete" in result["message"].lower()


@pytest.mark.asyncio
async def test_auto_pause_on_high_failure_rate(coordinator: Any) -> None:
    """Test that rollout auto-pauses when failure rate exceeds threshold."""
    # Create rollout with 20% auto-pause threshold
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2", "wp3", "wp4", "wp5"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=20,  # Pause if >20% fail
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]

    # Fail 2 devices (40% failure rate)
    devices = list(rollout_state.devices.values())
    devices[0].processors["main"].status = ProcessorStatus.FAILED
    devices[1].processors["main"].status = ProcessorStatus.FAILED

    # Process rollouts (should trigger auto-pause)
    await coordinator._process_rollouts()

    # Should be paused
    assert rollout_state.status == RolloutStatus.PAUSED


# ============================================================================
# Coverage for retry-failed and rollback paths
# ============================================================================


@pytest.mark.asyncio
async def test_retry_failed_devices(coordinator: Any) -> None:
    """Retry resets FAILED processors to PENDING and reactivates a FAILED rollout."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]

    # Force a FAILED processor and a FAILED rollout (simulating a finished
    # run where every device hit a non-recoverable failure).
    device = next(iter(rollout_state.devices.values()))
    device.processors["main"].status = ProcessorStatus.FAILED
    rollout_state.status = RolloutStatus.FAILED

    result = await coordinator.retry_failed_devices(rollout_id)

    assert result["status"] == "success"
    assert result["retried_count"] >= 1
    # Failed rollout transitions back to ACTIVE so the orchestration loop
    # can drive the retried processors forward again.
    assert rollout_state.status == RolloutStatus.ACTIVE
    assert device.processors["main"].status == ProcessorStatus.PENDING


@pytest.mark.asyncio
async def test_create_rollback(coordinator: Any) -> None:
    """Rollback reports node IDs of devices that completed successfully."""
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]

    # Force one device's overall_status to COMPLETED (the path the rollback
    # query reads). The other stays PENDING and should NOT appear in the
    # rollback list.
    devices = list(rollout_state.devices.values())
    devices[0].processors["main"].status = ProcessorStatus.COMPLETED
    # From_version is the pre-update version captured at creation.
    # The fixture's empty NodeRegistry leaves it None, so set it explicitly to
    # exercise the corrected "roll back to the previous version" behavior.
    devices[0].processors["main"].from_version = "0.9"

    result = await coordinator.create_rollback(rollout_id)

    assert result["status"] == "success"
    assert "rollback_node_ids" in result
    assert devices[0].node_id in result["rollback_node_ids"]
    assert devices[1].node_id not in result["rollback_node_ids"]
    # Rollback now targets the PREVIOUS version (0.9), not the just-deployed 1.5.
    assert result["original_firmware_targets"] == {"main": "0.9"}
    assert result["from_version_available"] is True


@pytest.mark.asyncio
async def test_create_rollback_no_completed_devices(coordinator: Any) -> None:
    """Rollback returns an error when no devices ever completed."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]

    # Don't transition any processor to COMPLETED — leave them all PENDING
    # (or force them to FAILED; either way no device satisfies the
    # COMPLETED predicate inside create_rollback).

    result = await coordinator.create_rollback(rollout_id)

    assert result["status"] == "error"
    assert "No completed devices" in result["message"]


@pytest.mark.asyncio
async def test_cancel_rollout_blocks_failed_state(coordinator: Any) -> None:
    """Cancel is intentionally blocked on a terminal FAILED rollout.

    The UI now shows a separate Dismiss action for terminal rollouts; the
    backend continues to reject Cancel on FAILED so we don't destroy the
    failure timestamp by overwriting status with `cancelled`.
    """
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    coordinator._active_rollouts[rollout_id].status = RolloutStatus.FAILED

    result = await coordinator.cancel_rollout(rollout_id)

    assert result["status"] == "error"
    assert "failed" in result["message"].lower()


@pytest.mark.asyncio
async def test_pause_refuses_when_it_cannot_be_recorded(coordinator: Any, mock_db_session: Any) -> None:
    """A pause we cannot remember making is the failure the record exists to prevent.

    Reporting success while the row still says ``active`` would quietly mislead
    the operator — they would believe the rollout was stopped, and the next
    deploy would resume it. Refusing leaves the rollout in the state it was
    already in and tells them so.
    """
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    mock_db_session.commit.side_effect = RuntimeError("disk full")

    outcome = await coordinator.pause_rollout(rollout_id)

    assert outcome["status"] == "error"
    assert "still active" in outcome["message"]
    assert coordinator._active_rollouts[rollout_id].status is RolloutStatus.ACTIVE
    assert mock_db_session.rollback.called
