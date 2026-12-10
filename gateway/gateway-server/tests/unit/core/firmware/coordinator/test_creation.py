# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for rollout creation."""

from typing import Any

import pytest

from src.core.firmware.firmware_state import ProcessorStatus, RolloutStatus


@pytest.mark.asyncio
async def test_create_rollout_success(coordinator: Any) -> None:
    """Test creating a new rollout."""
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2", "wp3"],
        firmware_targets={"main": "1.5", "coproc": "2.5"},
        stage_percentages=[10, 50, 100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    assert result["status"] == "success"
    assert "rollout_id" in result

    rollout_id = result["rollout_id"]
    assert rollout_id in coordinator._active_rollouts

    # Check rollout state
    rollout_state = coordinator._active_rollouts[rollout_id]
    assert rollout_state.status == RolloutStatus.ACTIVE
    assert len(rollout_state.devices) == 3
    assert len(rollout_state.stages) == 3


@pytest.mark.asyncio
async def test_create_rollout_assigns_devices_to_stages(coordinator: Any) -> None:
    """Test that devices are correctly distributed across stages."""
    result = await coordinator.create_rollout(
        node_ids=[f"wp{i}" for i in range(10)],  # 10 devices
        firmware_targets={"main": "1.5"},
        stage_percentages=[10, 50, 100],  # 1, 5, 4 devices
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]

    # Check stage assignments (deterministic)
    # Cumulative: 10% = 1, 50% = 5 total (4 more), 100% = 10 total (5 more)
    assert len(rollout_state.stages[0].device_ids) == 1  # 10% = 1 device
    assert len(rollout_state.stages[1].device_ids) == 4  # 50% = 4 more devices (cumulative 5)
    assert len(rollout_state.stages[2].device_ids) == 5  # 100% = 5 more devices (cumulative 10)


@pytest.mark.asyncio
async def test_create_rollout_skips_unnecessary_processors(coordinator: Any, mock_node_service: Any) -> None:
    """Test that rollout skips processors not in firmware_targets."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},  # Only main, no coproc
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]

    # main should be PENDING
    assert device.processors["main"].status == ProcessorStatus.PENDING

    # coproc should be SKIPPED (not in firmware_targets)
    assert device.processors["coproc"].status == ProcessorStatus.SKIPPED


@pytest.mark.asyncio
async def test_create_rollout_with_empty_node_list(coordinator: Any) -> None:
    """Test creating rollout with no nodes returns error."""
    result = await coordinator.create_rollout(
        node_ids=[],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    assert result["status"] == "error"
    assert "at least one node" in result["message"].lower()


@pytest.mark.asyncio
async def test_create_rollout_with_invalid_stage_percentages(coordinator: Any) -> None:
    """Test creating rollout with invalid stage percentages."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[10, 50, 90],  # Doesn't end with 100
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    assert result["status"] == "error"
    assert "must end with 100" in result["message"].lower()


@pytest.mark.asyncio
async def test_handles_empty_stages_gracefully(coordinator: Any) -> None:
    """Test that empty stages are stripped — only populated stages remain."""
    # 1 device with balanced [5, 25, 100] → only 1 stage after stripping
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[5, 25, 100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]

    # Empty stages should be stripped — only 1 stage remains
    assert len(rollout_state.stages) == 1
    assert rollout_state.stage_percentages == [100]
    assert len(rollout_state.stages[0].device_ids) == 1
    # All stages should have devices
    for stage in rollout_state.stages:
        assert len(stage.device_ids) > 0


@pytest.mark.asyncio
async def test_stage_stripping_preserves_all_devices(coordinator: Any) -> None:
    """Test that stage stripping doesn't lose any devices."""
    # 3 devices with conservative [5, 15, 35, 65, 100]
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2", "wp3"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[5, 15, 35, 65, 100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]

    # All 3 devices must still be assigned
    total_assigned = sum(len(s.device_ids) for s in rollout_state.stages)
    assert total_assigned == 3

    # No empty stages should remain
    for stage in rollout_state.stages:
        assert len(stage.device_ids) > 0

    # Last percentage must be 100
    assert rollout_state.stage_percentages[-1] == 100


class _Holder:
    def __init__(self, held: set[str]) -> None:
        self.held = held

    def held_node_ids(self) -> set[str]:
        return set(self.held)


@pytest.mark.asyncio
async def test_create_rollout_refuses_nodes_a_multicast_campaign_holds(coordinator: Any) -> None:
    """A running or paused campaign owns its nodes' fwMainSet; a rollout must not overwrite it."""
    holder = _Holder({"wp2"})
    coordinator.set_exclusion(holder)
    request: dict[str, Any] = {
        "node_ids": ["wp1", "wp2"],
        "firmware_targets": {"main": "1.5"},
        "stage_percentages": [100],
        "auto_advance_stages": False,
        "auto_pause_threshold": None,
        "created_by": "admin",
    }
    result = await coordinator.create_rollout(**request)
    assert result["status"] == "error"
    assert "multicast campaign" in result["message"]
    assert "wp2" in result["message"]

    # Stopping the campaign releases them: that is the apply hand-off.
    holder.held = set()
    assert (await coordinator.create_rollout(**request))["status"] == "success"
