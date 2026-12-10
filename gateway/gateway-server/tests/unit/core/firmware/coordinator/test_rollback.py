# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for create_rollback live/pruned/degenerate paths."""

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


def _proc(
    processor: str,
    *,
    target_version: str,
    status: ProcessorStatus,
    from_version: str | None,
) -> ProcessorState:
    return ProcessorState(
        processor=processor,
        target_version=target_version,
        status=status,
        from_version=from_version,
    )


def _device(
    node_id: str,
    processors: dict[str, ProcessorState],
) -> DeviceRolloutState:
    return DeviceRolloutState(
        node_id=node_id,
        stage_number=0,
        processors=processors,
    )


def _rollout(devices: list[DeviceRolloutState]) -> RolloutState:
    now = datetime(2026, 5, 22, 12, 0, 0, tzinfo=UTC)
    return RolloutState(
        rollout_id="rb-test",
        node_ids=[d.node_id for d in devices],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        scheduled_for=None,
        status=RolloutStatus.FAILED,
        devices={d.node_id: d for d in devices},
        stages=[],
        created_at=now,
        last_update_at=now,
    )


def _seed_live(coordinator: Any, rollout: RolloutState) -> str:
    coordinator._active_rollouts[rollout.rollout_id] = rollout
    return rollout.rollout_id


@pytest.mark.asyncio
async def test_rollback_live_uses_from_version(coordinator: Any) -> None:
    """Two completed devices, both from_version 0.9 → original target is 0.9, not 1.5."""
    rollout = _rollout(
        [
            _device(
                "wp1",
                {"main": _proc("main", target_version="1.5", status=ProcessorStatus.COMPLETED, from_version="0.9")},
            ),
            _device(
                "wp2",
                {"main": _proc("main", target_version="1.5", status=ProcessorStatus.COMPLETED, from_version="0.9")},
            ),
        ]
    )
    rollout_id = _seed_live(coordinator, rollout)

    result = await coordinator.create_rollback(rollout_id)

    assert result["status"] == "success"
    assert result["original_firmware_targets"] == {"main": "0.9"}
    assert result["from_version_available"] is True
    assert set(result["rollback_node_ids"]) == {"wp1", "wp2"}


@pytest.mark.asyncio
async def test_rollback_live_picks_mode_of_mixed_versions(coordinator: Any) -> None:
    """Mixed from_version (0.9 x2, 1.0 x1) → most-common 0.9."""
    rollout = _rollout(
        [
            _device(
                "wp1",
                {"main": _proc("main", target_version="1.5", status=ProcessorStatus.COMPLETED, from_version="0.9")},
            ),
            _device(
                "wp2",
                {"main": _proc("main", target_version="1.5", status=ProcessorStatus.COMPLETED, from_version="0.9")},
            ),
            _device(
                "wp3",
                {"main": _proc("main", target_version="1.5", status=ProcessorStatus.COMPLETED, from_version="1.0")},
            ),
        ]
    )
    rollout_id = _seed_live(coordinator, rollout)

    result = await coordinator.create_rollback(rollout_id)

    assert result["original_firmware_targets"] == {"main": "0.9"}
    assert result["from_version_available"] is True


@pytest.mark.asyncio
async def test_rollback_live_degenerate_from_version_equals_target(coordinator: Any) -> None:
    """Every from_version == target (rebuilt state) → empty targets, flag False, ids still listed."""
    rollout = _rollout(
        [
            _device(
                "wp1",
                {"main": _proc("main", target_version="1.5", status=ProcessorStatus.COMPLETED, from_version="1.5")},
            ),
            _device(
                "wp2",
                {"main": _proc("main", target_version="1.5", status=ProcessorStatus.COMPLETED, from_version="1.5")},
            ),
        ]
    )
    rollout_id = _seed_live(coordinator, rollout)

    result = await coordinator.create_rollback(rollout_id)

    assert result["status"] == "success"
    assert result["original_firmware_targets"] == {}
    assert result["from_version_available"] is False
    assert set(result["rollback_node_ids"]) == {"wp1", "wp2"}


@pytest.mark.asyncio
async def test_rollback_live_no_completed_devices_errors(coordinator: Any) -> None:
    """No COMPLETED device → error (guard, FE only shows the button when completed > 0)."""
    rollout = _rollout(
        [
            _device(
                "wp1", {"main": _proc("main", target_version="1.5", status=ProcessorStatus.FAILED, from_version="0.9")}
            ),
        ]
    )
    rollout_id = _seed_live(coordinator, rollout)

    result = await coordinator.create_rollback(rollout_id)

    assert result["status"] == "error"
    assert "No completed devices" in result["message"]


@pytest.mark.asyncio
async def test_rollback_pruned_degrades_honestly(coordinator: Any, mock_history_ring: Any) -> None:
    """Finalized (in history ring) with devices_completed=2 → flag False, empty targets, ids from ring."""
    mock_history_ring.record(
        rollout_id="rb-pruned",
        status="completed",
        firmware_targets={"main": "1.5"},
        total_devices=3,
        devices_completed=2,
        devices_failed=1,
        created_at=datetime(2026, 5, 22, tzinfo=UTC),
        finalized_at=datetime(2026, 5, 22, 1, tzinfo=UTC),
        node_ids=["wp1", "wp2", "wp3"],
    )

    result = await coordinator.create_rollback("rb-pruned")

    assert result["status"] == "success"
    assert result["from_version_available"] is False
    assert result["original_firmware_targets"] == {}
    assert result["rollback_node_ids"] == ["wp1", "wp2", "wp3"]


@pytest.mark.asyncio
async def test_rollback_pruned_zero_completed_errors(coordinator: Any, mock_history_ring: Any) -> None:
    """Finalized with devices_completed=0 → error, mirrors the live no-completed guard."""
    mock_history_ring.record(
        rollout_id="rb-pruned-0",
        status="cancelled",
        firmware_targets={"main": "1.5"},
        total_devices=1,
        devices_completed=0,
        devices_failed=0,
        created_at=datetime(2026, 5, 22, tzinfo=UTC),
        finalized_at=datetime(2026, 5, 22, 1, tzinfo=UTC),
        node_ids=["wp1"],
    )

    result = await coordinator.create_rollback("rb-pruned-0")

    assert result["status"] == "error"
    assert "No completed devices" in result["message"]


@pytest.mark.asyncio
async def test_rollback_not_found_errors(coordinator: Any) -> None:
    """Neither in memory nor ring → 'Rollout not found'."""
    result = await coordinator.create_rollback("nope")

    assert result["status"] == "error"
    assert "not found" in result["message"].lower()
