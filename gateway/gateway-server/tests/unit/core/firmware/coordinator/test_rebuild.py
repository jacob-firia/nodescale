# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for state rebuild from database."""

from datetime import UTC, datetime
from typing import Any

import pytest

from src.core.firmware.firmware_state import StageState
from src.core.firmware.use_cases.rollout_state_builder import (
    STAGE_TIMESTAMP_FIELDS,
    apply_stage_timestamps,
    resolve_resume_stage,
    serialize_stage_timestamps,
)
from src.infrastructure.persistence.models.firmware_models import FirmwareRollout
from src.mesh.features_desc import NODE_SET


def _held_canary_rollout(
    *,
    approved_stage: int,
    stage_percentages: list[int] | None = None,
    stage_timestamps: list[dict[str, str | None]] | None = None,
) -> FirmwareRollout:
    """A 2-stage main rollout whose stage-0 canary has already been updated."""
    return FirmwareRollout(
        rollout_id="rollout-1",
        created_at=datetime.now(UTC),
        created_by="admin",
        node_ids=["wp1", "wp2"],
        firmware_targets={"main": "1.5"},
        stage_percentages=stage_percentages if stage_percentages is not None else [50, 100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        status="active",
        finalized_at=None,
        approved_stage=approved_stage,
        stage_timestamps=stage_timestamps,
    )


def _mark_device_updated(coordinator: Any, node_id: str, version: float) -> None:
    """Make *node_id* report *version*, so it rebuilds as COMPLETED."""
    node = coordinator._node_registry.get_or_create(node_id)
    node.merge_feature_data(NODE_SET, {"fwMainCur": version, "fwMainPct": 100})


@pytest.mark.asyncio
async def test_rebuild_rollout_state_from_database(coordinator: Any, mock_db_session: Any) -> None:
    """Test rebuilding rollout state from database on restart."""
    # Create mock database rollout
    db_rollout = FirmwareRollout(
        rollout_id="rollout-1",
        created_at=datetime.now(UTC),
        created_by="admin",
        node_ids=["wp1", "wp2"],
        firmware_targets={"main": "1.5", "coproc": "2.5"},
        stage_percentages=[50, 100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        status="active",
        finalized_at=None,
    )

    mock_db_session.query.return_value.filter.return_value.all.return_value = [db_rollout]

    # Start coordinator (should rebuild state)
    await coordinator.start()

    # Check rebuilt state
    assert "rollout-1" in coordinator._active_rollouts
    rollout_state = coordinator._active_rollouts["rollout-1"]

    # Should have correct structure
    assert len(rollout_state.devices) == 2
    assert len(rollout_state.stages) == 2
    assert rollout_state.stages[0].target_percentage == 50
    assert rollout_state.stages[1].target_percentage == 100

    # Stage assignments should be deterministic
    assert len(rollout_state.stages[0].device_ids) == 1  # 50% of 2 = 1
    assert len(rollout_state.stages[1].device_ids) == 1  # remaining 1

    await coordinator.stop()


@pytest.mark.asyncio
async def test_rebuild_finds_current_stage(coordinator: Any, mock_db_session: Any) -> None:
    """Test that rebuild correctly identifies current stage."""
    # Create mock database rollout
    db_rollout = FirmwareRollout(
        rollout_id="rollout-1",
        created_at=datetime.now(UTC),
        created_by="admin",
        node_ids=["wp1", "wp2", "wp3"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[33, 66, 100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        status="active",
        finalized_at=None,
    )

    mock_db_session.query.return_value.filter.return_value.all.return_value = [db_rollout]

    # Start coordinator
    await coordinator.start()

    rollout_state = coordinator._active_rollouts["rollout-1"]

    # Current stage should be 0 (first stage with non-terminal devices)
    assert rollout_state.current_stage == 0

    await coordinator.stop()


@pytest.mark.parametrize(
    ("progress_stage", "approved_stage", "total_stages", "expected"),
    [
        # The gate: device state says stage 1, but nobody approved it.
        (1, 0, 2, 0),
        # Approved — resume where the work actually is.
        (1, 1, 2, 1),
        # Progress behind the approval (a stage-0 device went non-terminal
        # again): the earlier stage still needs attention, so drop back.
        (0, 1, 2, 0),
        # Single-stage rollout has no gate to skip.
        (0, 0, 1, 0),
        # Approval recorded against a stage count that no longer exists
        # (a node left the rollout, so stripping produced fewer stages).
        (1, 5, 2, 1),
        # Defensive: never return a negative stage.
        (0, 0, 0, 0),
    ],
)
def test_resolve_resume_stage(progress_stage: int, approved_stage: int, total_stages: int, expected: int) -> None:
    """Resume point is capped by the approval and clamped into range."""
    assert (
        resolve_resume_stage(
            progress_stage=progress_stage,
            approved_stage=approved_stage,
            total_stages=total_stages,
        )
        == expected
    )


@pytest.mark.asyncio
async def test_rebuild_holds_at_gate_that_was_never_approved(coordinator: Any, mock_db_session: Any) -> None:
    """A restart must not walk a held rollout through its approval gate.

    Stage 0's canary is already at the target version, so device state alone
    points at stage 1 — which is exactly the stage the gate is holding back.
    """
    db_rollout = _held_canary_rollout(approved_stage=0)
    mock_db_session.query.return_value.filter.return_value.all.return_value = [db_rollout]
    _mark_device_updated(coordinator, "wp1", 1.5)

    await coordinator.start()
    rollout_state = coordinator._active_rollouts["rollout-1"]

    # The canary rebuilt as done...
    assert rollout_state.stages[0].is_complete(rollout_state.devices)
    # ...but the rollout is still parked at the gate, not running stage 1.
    assert rollout_state.current_stage == 0
    assert rollout_state.awaiting_approval is True

    await coordinator.stop()


@pytest.mark.asyncio
async def test_rebuild_resumes_at_approved_stage(coordinator: Any, mock_db_session: Any) -> None:
    """Once the gate was approved, a restart resumes past it."""
    db_rollout = _held_canary_rollout(approved_stage=1)
    mock_db_session.query.return_value.filter.return_value.all.return_value = [db_rollout]
    _mark_device_updated(coordinator, "wp1", 1.5)

    await coordinator.start()
    rollout_state = coordinator._active_rollouts["rollout-1"]

    assert rollout_state.current_stage == 1
    assert rollout_state.awaiting_approval is False

    await coordinator.stop()


def test_stage_timestamps_round_trip() -> None:
    """Serialize then apply restores every stage clock field."""
    original = [
        StageState(stage_number=0, target_percentage=50),
        StageState(stage_number=1, target_percentage=100),
    ]
    original[0].started_at = datetime(2026, 8, 17, 21, 30, tzinfo=UTC)
    original[0].completed_at = datetime(2026, 8, 17, 21, 37, tzinfo=UTC)
    original[1].approved_at = datetime(2026, 8, 17, 21, 38, tzinfo=UTC)
    original[1].soak_until = datetime(2026, 8, 17, 22, 8, tzinfo=UTC)

    rebuilt = [
        StageState(stage_number=0, target_percentage=50),
        StageState(stage_number=1, target_percentage=100),
    ]
    apply_stage_timestamps(rebuilt, serialize_stage_timestamps(original))

    for before, after in zip(original, rebuilt, strict=True):
        for field in STAGE_TIMESTAMP_FIELDS:
            assert getattr(after, field) == getattr(before, field), field


@pytest.mark.parametrize(
    "stored",
    [
        None,
        [],
        "not-a-list",
        [None, None],
        [{"completed_at": "gibberish"}],
        # More entries than the rollout now has stages (a node left it).
        [{"completed_at": None}, {"completed_at": None}, {"completed_at": None}],
    ],
)
def test_apply_stage_timestamps_tolerates_unusable_payloads(stored: Any) -> None:
    """A damaged or mismatched clock costs the timing, never the rebuild."""
    stages = [StageState(stage_number=0, target_percentage=100)]

    apply_stage_timestamps(stages, stored)

    assert stages[0].completed_at is None


@pytest.mark.asyncio
async def test_rebuild_restores_the_hold_start_time(coordinator: Any, mock_db_session: Any) -> None:
    """The hold's start time survives a restart, rather than resetting to now.

    holdingSince is the current stage's completion time, so if the rebuild
    dropped it the orchestrator would re-stamp the stage on its next tick and
    a hold running for hours would present as one that just began.
    """
    finished_at = datetime(2026, 8, 17, 21, 37, 22, tzinfo=UTC)
    db_rollout = _held_canary_rollout(
        approved_stage=0,
        stage_timestamps=[{"completed_at": finished_at.isoformat()}, {}],
    )
    mock_db_session.query.return_value.filter.return_value.all.return_value = [db_rollout]
    _mark_device_updated(coordinator, "wp1", 1.5)

    await coordinator.start()
    rollout_state = coordinator._active_rollouts["rollout-1"]

    assert rollout_state.awaiting_approval is True
    assert rollout_state.stages[0].completed_at == finished_at
    assert rollout_state.holding_since == finished_at

    await coordinator.stop()


@pytest.mark.asyncio
async def test_rebuild_defaults_to_stage_zero_for_legacy_rows(coordinator: Any, mock_db_session: Any) -> None:
    """A row predating the approved_stage column resumes at stage 0.

    Rollouts written before the column existed are backfilled to 0, so an
    in-flight staged rollout re-asks for the approvals it already had rather
    than assuming them — the safe direction across an upgrade.
    """
    db_rollout = _held_canary_rollout(approved_stage=0)
    del db_rollout.approved_stage
    mock_db_session.query.return_value.filter.return_value.all.return_value = [db_rollout]
    _mark_device_updated(coordinator, "wp1", 1.5)

    await coordinator.start()

    assert coordinator._active_rollouts["rollout-1"].current_stage == 0

    await coordinator.stop()
