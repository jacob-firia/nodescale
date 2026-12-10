# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Throttled commit phase for the main SoC's (main) download-then-commit."""

from typing import Any

import pytest

from src.core.firmware.constants import FwOtaState
from src.core.firmware.firmware_state import MainPhase, ProcessorStatus
from src.core.firmware.use_cases.rollout_orchestration import (
    commit_processor,
    count_devices_committing,
)
from src.mesh.features_desc import NODE_SET


def _committed_fwmaincmt(mock_mesh_service: Any) -> list[str]:
    """Node IDs that received an fwMainCmt write."""
    return [
        c[0][0]
        for c in mock_mesh_service.set_desired_property.call_args_list
        if len(c[0]) >= 3 and c[0][2] == "fwMainCmt"
    ]


#: What a main that has downloaded and armed reports about itself.
_ARMED_NODE_DATA = {
    "fwMainCur": 1.0,
    "fwMainSet": 1.5,
    "fwMainPct": 100,
    "fwMainSta": int(FwOtaState.ARMED),
    "fwMainArm": 1.5,
    "fwMainErr": 0,
}


def _arm_all_main(rollout_state: Any, coordinator: Any) -> None:
    """Arm every main in the rollout, in memory *and* on the device.

    Both halves are needed. State sync runs before the commit barrier on every
    tick and reconciles the in-memory phase against what the device reports, so
    an in-memory ARMED backed by a device still reporting an idle main is
    rewound before the barrier is evaluated. Seeding the registry keeps the
    fixture self-consistent: these devices are armed because they say they are.
    """
    for device in rollout_state.devices.values():
        proc = device.processors["main"]
        proc.status = ProcessorStatus.IN_PROGRESS
        proc.main_phase = MainPhase.ARMED
        node = coordinator._node_registry.get_or_create(device.node_id)
        node.merge_feature_data(NODE_SET, dict(_ARMED_NODE_DATA))


@pytest.mark.asyncio
async def test_commit_writes_fwmaincmt_and_sets_committing(coordinator: Any, mock_mesh_service: Any) -> None:
    """commit_processor writes fwMainCmt=target via the canonical path and moves
    the processor to COMMITTING."""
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
    proc.main_phase = MainPhase.ARMED

    await commit_processor(
        rollout_state,
        device,
        proc,
        coordinator._node_adapter,
        coordinator._store,
        coordinator._mesh_service,
        event_log=coordinator._event_log,
    )

    assert _committed_fwmaincmt(mock_mesh_service) == ["wp1"]
    assert proc.main_phase == MainPhase.COMMITTING


@pytest.mark.asyncio
async def test_commit_offline_device_stays_armed(coordinator: Any, mock_mesh_service: Any) -> None:
    """An offline device at commit time is NOT failed — the image is held, so it
    stays ARMED and is retried later."""
    result = await coordinator.create_rollout(
        node_ids=["offline-wp"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_state = coordinator._active_rollouts[result["rollout_id"]]
    device = rollout_state.devices["offline-wp"]
    proc = device.processors["main"]
    proc.status = ProcessorStatus.IN_PROGRESS
    proc.main_phase = MainPhase.ARMED

    await commit_processor(
        rollout_state,
        device,
        proc,
        coordinator._node_adapter,
        coordinator._store,
        coordinator._mesh_service,
        event_log=coordinator._event_log,
    )

    assert _committed_fwmaincmt(mock_mesh_service) == []
    assert proc.main_phase == MainPhase.ARMED
    assert proc.status == ProcessorStatus.IN_PROGRESS


@pytest.mark.asyncio
async def test_commit_throttled_by_max_concurrent(coordinator: Any, mock_mesh_service: Any) -> None:
    """With all devices armed and max_concurrent=2, one barrier tick commits at
    most max_concurrent devices."""
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2", "wp3", "wp4"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
        max_concurrent=2,
    )
    rollout_state = coordinator._active_rollouts[result["rollout_id"]]
    _arm_all_main(rollout_state, coordinator)

    # Every device is armed and says so, so the barrier is satisfied and the
    # commit phase runs, throttled by max_concurrent.
    await coordinator._process_rollouts()

    assert len(_committed_fwmaincmt(mock_mesh_service)) == 2
    assert count_devices_committing(rollout_state) == 2


@pytest.mark.asyncio
async def test_commit_completes_remaining_on_next_tick(coordinator: Any, mock_mesh_service: Any) -> None:
    """Stragglers commit on a later tick once earlier committers free slots."""
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2", "wp3"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
        max_concurrent=2,
    )
    rollout_state = coordinator._active_rollouts[result["rollout_id"]]
    _arm_all_main(rollout_state, coordinator)

    await coordinator._process_rollouts()
    assert len(_committed_fwmaincmt(mock_mesh_service)) == 2

    # The two committed devices finish their reboot (mark COMPLETED) freeing slots.
    committing = [d for d in rollout_state.devices.values() if d.processors["main"].main_phase == MainPhase.COMMITTING]
    for d in committing:
        d.processors["main"].status = ProcessorStatus.COMPLETED
        d.processors["main"].main_phase = None

    await coordinator._process_rollouts()
    # The 3rd device (still ARMED) is now committed.
    assert len(_committed_fwmaincmt(mock_mesh_service)) == 3


@pytest.mark.asyncio
async def test_commit_releases_deepest_level_first(coordinator: Any, mock_mesh_service: Any) -> None:
    """Each tick commits only the deepest mesh level with armed nodes, so a
    parent is never told to reboot before its children have their commit."""
    result = await coordinator.create_rollout(
        node_ids=["root", "mid", "leaf"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
        max_concurrent=10,  # not throttle-bound; ordering is the only gate
    )
    rollout_state = coordinator._active_rollouts[result["rollout_id"]]
    _arm_all_main(rollout_state, coordinator)
    # Seed depths directly (root=0 nearest BR, leaf=2 deepest), bypassing the
    # topology lookup. _commit_armed_devices caches this and won't recompute.
    rollout_state.stages[0].commit_device_depths = {"root": 0, "mid": 1, "leaf": 2}

    def _complete(node_id: str) -> None:
        proc = rollout_state.devices[node_id].processors["main"]
        proc.status = ProcessorStatus.COMPLETED
        proc.main_phase = None

    await coordinator._process_rollouts()
    assert _committed_fwmaincmt(mock_mesh_service) == ["leaf"]
    _complete("leaf")  # leaf rebooted + rejoined

    await coordinator._process_rollouts()
    assert _committed_fwmaincmt(mock_mesh_service) == ["leaf", "mid"]
    _complete("mid")

    await coordinator._process_rollouts()
    assert _committed_fwmaincmt(mock_mesh_service) == ["leaf", "mid", "root"]
