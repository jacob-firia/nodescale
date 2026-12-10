# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for RolloutCoordinator.get_active_node_ids()."""

from typing import Any

import pytest

from src.core.firmware.firmware_state import RolloutStatus


@pytest.mark.asyncio
async def test_active_node_ids_includes_non_terminal_rollout(coordinator: Any) -> None:
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]

    assert coordinator.get_active_node_ids() == {"wp1", "wp2"}

    # Terminal rollouts are excluded.
    coordinator._active_rollouts[rollout_id].status = RolloutStatus.COMPLETED
    assert coordinator.get_active_node_ids() == set()


@pytest.mark.asyncio
async def test_active_node_ids_excludes_failed_and_cancelled(coordinator: Any) -> None:
    result = await coordinator.create_rollout(
        node_ids=["wpA"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]

    coordinator._active_rollouts[rollout_id].status = RolloutStatus.FAILED
    assert coordinator.get_active_node_ids() == set()

    coordinator._active_rollouts[rollout_id].status = RolloutStatus.CANCELLED
    assert coordinator.get_active_node_ids() == set()
