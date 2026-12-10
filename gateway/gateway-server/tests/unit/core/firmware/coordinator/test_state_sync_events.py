# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for device-level event logging in state_sync."""

from typing import Any

import pytest

from src.core.firmware.constants import FwOtaState
from src.core.firmware.firmware_state import ProcessorStatus
from src.core.firmware.use_cases.rollout_state_sync import sync_device_state
from tests.unit.core.firmware.coordinator.conftest import _seed_firmware_registry


@pytest.mark.unit
@pytest.mark.asyncio
async def test_completion_logs_event(
    coordinator: Any,
    mock_node_service: Any,
    mock_event_log: Any,
    mock_mesh_service: Any,
) -> None:
    """Processor completion detected by state_sync should log device_completed."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "2.0"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]

    # Set main to IN_PROGRESS
    device.processors["main"].status = ProcessorStatus.IN_PROGRESS
    device.processors["main"].target_version = "2.0"

    # Simulate device reporting version match via node registry
    registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwMainCur": 2.0,
            "fwMainSet": 2.0,
            "fwMainPct": 100,
        },
    )

    await sync_device_state(
        rollout_state,
        device,
        mock_node_service,
        registry,
        event_log=mock_event_log,
    )

    events = mock_event_log.get_events(rollout_id)
    completed_events = [e for e in events if e.event_type == "device_completed"]
    assert len(completed_events) == 1
    assert completed_events[0].details["processor"] == "main"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_reported_ack_logs_event(
    coordinator: Any,
    mock_node_service: Any,
    mock_event_log: Any,
    mock_mesh_service: Any,
) -> None:
    """A reported DOWNLOADING while in progress logs device_ack."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "2.0"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]

    device.processors["main"].status = ProcessorStatus.IN_PROGRESS
    device.processors["main"].target_version = "2.0"

    # The device reports it is working on the request; its version does not match yet.
    registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwMainSet": 2.0,
            "fwMainCur": 1.0,  # Not yet at target
            "fwMainPct": 0,
            "fwMainSta": int(FwOtaState.DOWNLOADING),  # its ack
        },
    )

    await sync_device_state(
        rollout_state,
        device,
        mock_node_service,
        registry,
        event_log=mock_event_log,
    )

    events = mock_event_log.get_events(rollout_id)
    ack_events = [e for e in events if e.event_type == "device_ack"]
    assert len(ack_events) == 1
    assert ack_events[0].details["reason"] == "reported_ota_state"
