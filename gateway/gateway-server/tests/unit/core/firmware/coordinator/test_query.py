# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for rollout query operations."""

from datetime import UTC, datetime
from typing import Any

import pytest

from src.core.firmware.firmware_state import ProcessorStatus
from src.core.firmware.use_cases.rollout_history_ring import RolloutHistoryRing
from src.core.shared.clock import now


@pytest.mark.asyncio
async def test_device_dict_emits_reboot_and_retry_fields(coordinator: Any) -> None:
    """_build_device_dict surfaces is_rebooting and next_retry_at per processor."""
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
    proc.is_rebooting = True
    proc.next_retry_at = now()

    status = await coordinator.get_rollout_status(rollout_id)
    main = status["devices"][0]["processors"]["main"]
    assert main["is_rebooting"] is True
    assert main["next_retry_at"] == proc.next_retry_at


@pytest.mark.asyncio
async def test_get_rollout_status(coordinator: Any) -> None:
    """Test getting rollout status."""
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    status = await coordinator.get_rollout_status(rollout_id)

    assert status is not None
    assert status["rollout_id"] == rollout_id
    assert status["status"] == "active"
    assert status["total_devices"] == 2
    assert "devices" in status
    assert "stages" in status

    devices_by_id = {d["node_id"]: d for d in status["devices"]}
    assert "wp1" in devices_by_id
    assert "wp2" in devices_by_id
    assert devices_by_id["wp1"]["name"] == "wp1"
    assert devices_by_id["wp2"]["name"] == "wp2"


@pytest.mark.asyncio
async def test_get_rollout_status_not_found(coordinator: Any) -> None:
    """Test getting status for non-existent rollout."""
    status = await coordinator.get_rollout_status("invalid-id")
    assert status is None


@pytest.mark.asyncio
async def test_list_rollouts(coordinator: Any) -> None:
    """Test listing all rollouts."""
    await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    await coordinator.create_rollout(
        node_ids=["wp2"],
        firmware_targets={"coproc": "2.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollouts = await coordinator.list_rollouts()

    assert len(rollouts) == 2
    assert all("rollout_id" in r for r in rollouts)
    assert all("status" in r for r in rollouts)
    assert all("overall_progress" in r for r in rollouts)
    assert all(0 <= r["overall_progress"] <= 100 for r in rollouts)


@pytest.mark.asyncio
async def test_get_rollout_status_ring_fallback(coordinator: Any, mock_history_ring: RolloutHistoryRing) -> None:
    """A finalized rollout (not in memory) is served from the history ring."""
    coordinator._active_rollouts.clear()
    mock_history_ring.record(
        rollout_id="rollout-finalized",
        status="completed",
        firmware_targets={"main": "1.5"},
        total_devices=3,
        devices_completed=3,
        devices_failed=1,
        created_at=datetime(2026, 5, 22, tzinfo=UTC),
        finalized_at=datetime(2026, 5, 22, 1, tzinfo=UTC),
        node_ids=["wp1", "wp2", "wp3"],
    )

    status = await coordinator.get_rollout_status("rollout-finalized")

    assert status is not None
    assert status["status"] == "completed"
    assert status["devices_completed"] == 3
    assert status["devices_failed"] == 1
    assert status["had_failures"] is True
    assert status["total_devices"] == 3
    assert status["devices"] == []
    assert status["overall_progress"] == 100.0


@pytest.mark.asyncio
async def test_a_finished_rollout_answers_with_its_device_results(
    coordinator: Any, mock_history_ring: RolloutHistoryRing, mock_db_session: Any
) -> None:
    """The ring holds counts; the devices come from the row, kept at finalization."""
    from src.infrastructure.persistence.models.firmware_models import FirmwareRollout

    coordinator._active_rollouts.clear()
    mock_history_ring.record(
        rollout_id="rollout-finalized",
        status="failed",
        firmware_targets={"app": "crash@0.1.0"},
        total_devices=1,
        devices_completed=0,
        devices_failed=1,
        created_at=datetime(2026, 10, 10, tzinfo=UTC),
        finalized_at=datetime(2026, 10, 10, 1, tzinfo=UTC),
        node_ids=["wp1"],
    )
    failed = {
        "node_id": "wp1",
        "name": "N-1",
        "stage_number": 0,
        "overall_status": "failed",
        "overall_progress": 80.0,
        "processors": {
            "app": {
                "status": "failed",
                "target_version": "crash@0.1.0",
                "current_version": "envsensor@0.3.0",
                "from_version": "envsensor@0.3.0",
                "progress_percent": 80,
                "error_code": "app_trial_failed",
                "error_message": "the node rolled back",
                "is_rebooting": False,
                "next_retry_at": None,
                "target_acked": True,
                "retry_count": 0,
                "main_phase": None,
                "commit_sent_at": None,
            }
        },
    }
    mock_db_session.add(
        FirmwareRollout(rollout_id="rollout-finalized", status="failed", created_by="admin", device_results=[failed])
    )

    status = await coordinator.get_rollout_status("rollout-finalized")

    assert status is not None
    assert status["devices"] == [failed]
    assert status["error_summary"] == {"app_trial_failed": 1}
    assert status["created_by"] == "admin"


@pytest.mark.asyncio
async def test_get_rollout_status_ring_miss_returns_none(coordinator: Any) -> None:
    """Unknown id: not in memory and not in ring -> None (route raises 404)."""
    coordinator._active_rollouts.clear()
    status = await coordinator.get_rollout_status("nope")
    assert status is None


@pytest.mark.asyncio
async def test_list_rollouts_includes_ring_history(coordinator: Any, mock_history_ring: RolloutHistoryRing) -> None:
    """In-memory rollouts come first; ring entries are appended; every item carries had_failures."""
    await coordinator.create_rollout(
        node_ids=["wp-live"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    live_id = next(iter(coordinator._active_rollouts))

    mock_history_ring.record(
        rollout_id="rollout-old",
        status="completed",
        firmware_targets={"main": "1.5"},
        total_devices=3,
        devices_completed=2,
        devices_failed=1,
        created_at=datetime(2026, 5, 20, tzinfo=UTC),
        finalized_at=datetime(2026, 5, 20, 1, tzinfo=UTC),
        node_ids=["wpA", "wpB", "wpC"],
    )

    rollouts = await coordinator.list_rollouts()

    ids = [r["rollout_id"] for r in rollouts]
    assert live_id in ids
    assert "rollout-old" in ids
    assert all("had_failures" in r for r in rollouts)

    old = next(r for r in rollouts if r["rollout_id"] == "rollout-old")
    assert old["devices_completed"] == 2
    assert old["devices_failed"] == 1
    assert old["had_failures"] is True
    assert old["total_devices"] == 3
    assert old["overall_progress"] == 100.0


async def _drive_canary_stage_to_completion(coordinator: Any, rollout_id: str, canary_id: str) -> Any:
    """Mark every processor of one device COMPLETED, as state-sync would."""
    rollout = coordinator._active_rollouts[rollout_id]
    device = rollout.devices[canary_id]
    for proc in device.processors.values():
        if proc.status == ProcessorStatus.SKIPPED:
            continue
        proc.status = ProcessorStatus.COMPLETED
        proc.progress_percent = 100
        proc.completed_at = now()
    return rollout


@pytest.mark.asyncio
async def test_status_reports_the_approval_hold_after_the_canary_stage(coordinator: Any) -> None:
    """A staged rollout whose canary finished reports awaiting_approval + holding_since."""
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[50, 100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="bob",
    )
    rollout_id = result["rollout_id"]

    before = await coordinator.get_rollout_status(rollout_id)
    assert before["awaiting_approval"] is False
    assert before["holding_since"] is None
    assert before["created_by"] == "bob"
    assert before["auto_advance_stages"] is False

    rollout = await _drive_canary_stage_to_completion(coordinator, rollout_id, "wp1")

    holding = await coordinator.get_rollout_status(rollout_id)
    assert holding["awaiting_approval"] is True
    assert holding["holding_since"] == rollout.devices["wp1"].processors["main"].completed_at

    summary = next(r for r in await coordinator.list_rollouts() if r["rollout_id"] == rollout_id)
    assert summary["awaiting_approval"] is True
    assert summary["holding_since"] is not None


@pytest.mark.asyncio
async def test_approving_the_gate_clears_the_hold(coordinator: Any) -> None:
    """approve_next_stage moves the rollout on, so the hold state reverts."""
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[50, 100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="bob",
    )
    rollout_id = result["rollout_id"]
    await _drive_canary_stage_to_completion(coordinator, rollout_id, "wp1")

    approve = await coordinator.approve_next_stage(rollout_id)
    assert approve["status"] == "success"

    after = await coordinator.get_rollout_status(rollout_id)
    assert after["awaiting_approval"] is False
    assert after["holding_since"] is None
    assert after["current_stage"] == 1


@pytest.mark.asyncio
async def test_single_stage_rollout_never_reports_a_hold(coordinator: Any) -> None:
    """[100] has no gate, so a completed device is progress, not a hold."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    await _drive_canary_stage_to_completion(coordinator, rollout_id, "wp1")

    status = await coordinator.get_rollout_status(rollout_id)
    assert status["awaiting_approval"] is False
    assert status["holding_since"] is None


@pytest.mark.asyncio
async def test_history_entries_are_never_holding(coordinator: Any, mock_history_ring: RolloutHistoryRing) -> None:
    """The finalized-rollout projection carries the hold fields as not-holding."""
    coordinator._active_rollouts.clear()
    mock_history_ring.record(
        rollout_id="rollout-finalized",
        status="completed",
        firmware_targets={"main": "1.5"},
        total_devices=1,
        devices_completed=1,
        devices_failed=0,
        created_at=datetime(2026, 8, 17, tzinfo=UTC),
        finalized_at=datetime(2026, 8, 17, 1, tzinfo=UTC),
        node_ids=["wp1"],
    )

    status = await coordinator.get_rollout_status("rollout-finalized")
    assert status["awaiting_approval"] is False
    assert status["holding_since"] is None

    summary = next(r for r in await coordinator.list_rollouts() if r["rollout_id"] == "rollout-finalized")
    assert summary["awaiting_approval"] is False
    assert summary["holding_since"] is None
