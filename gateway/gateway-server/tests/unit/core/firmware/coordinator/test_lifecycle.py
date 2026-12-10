# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for RolloutCoordinator lifecycle management."""

import json
from datetime import UTC, datetime
from typing import Any

import pytest

from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    ProcessorState,
    ProcessorStatus,
    RolloutState,
    RolloutStatus,
)
from src.core.shared.clock import epoch
from src.infrastructure.persistence.models.firmware_models import FirmwareRollout


@pytest.mark.asyncio
async def test_coordinator_start_stop(coordinator: Any) -> None:
    """Test coordinator lifecycle - start and stop."""
    await coordinator.start()
    assert coordinator._task is not None
    assert not coordinator._task.done()
    await coordinator.stop()
    assert coordinator._task.done()


@pytest.mark.asyncio
async def test_coordinator_loads_active_rollouts_on_start(coordinator: Any, mock_db_session: Any) -> None:
    """Test coordinator loads incomplete rollouts from database on startup."""
    db_rollout = FirmwareRollout(
        rollout_id="rollout-1",
        created_at=datetime.now(UTC),
        created_by="admin",
        node_ids=["wp1", "wp2", "wp3"],
        firmware_targets={"main": "1.5", "coproc": "2.5"},
        stage_percentages=[10, 50, 100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        status="active",
        finalized_at=None,
    )
    mock_db_session.query.return_value.filter.return_value.all.return_value = [db_rollout]

    await coordinator.start()
    assert "rollout-1" in coordinator._active_rollouts
    rollout_state = coordinator._active_rollouts["rollout-1"]
    assert rollout_state.rollout_id == "rollout-1"
    assert len(rollout_state.devices) == 3
    await coordinator.stop()


def _mixed_outcome_rollout() -> RolloutState:
    """One device COMPLETED, one device FAILED (non-retryable -> terminal)."""
    return RolloutState(
        rollout_id="rollout-mixed",
        node_ids=["wp-ok", "wp-bad"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        scheduled_for=None,
        status=RolloutStatus.ACTIVE,
        devices={
            "wp-ok": DeviceRolloutState(
                node_id="wp-ok",
                stage_number=0,
                processors={
                    "main": ProcessorState(
                        processor="main",
                        target_version="1.5",
                        status=ProcessorStatus.COMPLETED,
                        progress_percent=100,
                    ),
                },
            ),
            "wp-bad": DeviceRolloutState(
                node_id="wp-bad",
                stage_number=0,
                processors={
                    "main": ProcessorState(
                        processor="main",
                        target_version="1.5",
                        status=ProcessorStatus.FAILED,
                        error_code="timeout_stall",
                        error_message="no progress for 1800 s",
                        next_retry_at=datetime.now(UTC),
                    ),
                },
            ),
        },
        stages=[],
        created_at=datetime.now(UTC),
        last_update_at=datetime.now(UTC),
    )


def test_finalize_rollout_records_to_ring_and_retains_the_row(coordinator, mock_db_session, mock_history_ring) -> None:
    """_finalize_rollout appends to the ring, stamps the row, removes from dict.

    The row is stamped terminal and kept, so a finished rollout outlives the
    in-memory ring bounded by the process: the startup reload already filters on pending/active/paused, so retaining it
    costs one write and buys a record that outlives the next deploy.
    """
    row = FirmwareRollout(
        rollout_id="rollout-mixed",
        created_at=epoch(),
        created_by="admin",
        node_ids=["wp-ok", "wp-bad"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        status="active",
    )
    mock_db_session.add(row)

    rollout = _mixed_outcome_rollout()
    coordinator._active_rollouts["rollout-mixed"] = rollout
    coordinator._finalize_rollout(rollout)

    entry = mock_history_ring.get_by_id("rollout-mixed")
    assert entry is not None
    assert entry.devices_completed == 1
    assert entry.devices_failed == 1
    assert entry.status == "completed"
    assert entry.node_ids == ["wp-ok", "wp-bad"]

    assert not mock_db_session.query.return_value.filter_by.return_value.delete.called
    assert row.status == "completed"
    assert row.finalized_at is not None
    assert row.devices_completed == 1
    assert row.devices_failed == 1
    assert mock_db_session.commit.called
    assert "rollout-mixed" not in coordinator._active_rollouts


def test_finalize_keeps_what_happened_to_each_device(coordinator, mock_db_session) -> None:
    """The row keeps each device's result, JSON-safe, for /devices once it is gone.

    Without them a finished rollout would answer its devices with an empty
    list, so its record could say one failed and never which, or why.
    """
    row = FirmwareRollout(
        rollout_id="rollout-mixed",
        created_at=epoch(),
        created_by="admin",
        node_ids=["wp-ok", "wp-bad"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        status="active",
    )
    mock_db_session.add(row)
    rollout = _mixed_outcome_rollout()
    coordinator._active_rollouts["rollout-mixed"] = rollout

    coordinator._finalize_rollout(rollout)

    assert row.device_results is not None
    results = {d["node_id"]: d for d in row.device_results}
    bad = results["wp-bad"]["processors"]["main"]
    assert results["wp-bad"]["overall_status"] == "failed"
    assert bad["error_code"] == "timeout_stall"
    assert bad["error_message"] == "no progress for 1800 s"
    # A finished processor waits on no retry; the stamp is not kept.
    assert bad["next_retry_at"] is None
    assert results["wp-ok"]["processors"]["main"]["status"] == "completed"
    json.dumps(row.device_results)


def test_finalize_is_safe_to_reach_twice(coordinator, mock_history_ring) -> None:
    """A cancel landing mid-tick can drive finalization twice.

    _process_rollouts iterates a snapshot of the active-rollout dict and does
    not re-check membership after awaiting process_stage, so the tick's
    completion check can reach a rollout the cancel already finalized. That used
    to raise KeyError out of the orchestration loop.
    """
    rollout = _mixed_outcome_rollout()
    coordinator._active_rollouts["rollout-mixed"] = rollout

    coordinator._finalize_rollout(rollout)
    coordinator._finalize_rollout(rollout)

    assert "rollout-mixed" not in coordinator._active_rollouts
