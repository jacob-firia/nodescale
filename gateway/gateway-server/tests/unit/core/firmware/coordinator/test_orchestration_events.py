# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for device-level event logging in orchestration."""

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import Mock

import pytest

from src.core.firmware.firmware_state import ProcessorState, ProcessorStatus
from src.core.firmware.use_cases.rollout_orchestration import (
    _check_processor_timeouts,
    _retry_failed_processors,
    trigger_processor_batch,
)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_trigger_success_logs_event(
    coordinator: Any,
    mock_node_service: Any,
    mock_event_log: Any,
    mock_store: Any,
    mock_mesh_service: Any,
) -> None:
    """Successful canonical write should record a device_trigger_sent event."""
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
    proc_state = device.processors["main"]

    await trigger_processor_batch(
        rollout_state,
        device,
        proc_state,
        mock_node_service,
        mock_store,
        mock_mesh_service,
        event_log=mock_event_log,
    )

    events = mock_event_log.get_events(rollout_id)
    trigger_events = [e for e in events if e.event_type == "device_trigger_sent"]
    assert len(trigger_events) == 1
    assert trigger_events[0].details["device_id"] == "wp1"
    assert trigger_events[0].details["processor"] == "main"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_trigger_failure_logs_event_with_details(
    coordinator: Any,
    mock_node_service: Any,
    mock_event_log: Any,
    mock_store: Any,
    mock_mesh_service: Any,
    monkeypatch: Any,
) -> None:
    """Failed canonical write should record a device_trigger_failed event with details."""

    # Patch the canonical write to return an error result so the
    # orchestration layer logs the failure with its details.
    def fake_set_device_properties(*_args: Any, **_kwargs: Any) -> Any:
        from src.core.devices.schemas.commands_responses import SetDevicePropertiesResponse

        return SetDevicePropertiesResponse(
            status="failed",
            message="CoAP timeout",
            applied_properties={},
            failed_properties={"fwMainSet": ["timeout"]},
            sync_states={"fwMainSet": {"_": {"sync_status": "pending"}}},
        )

    monkeypatch.setattr(
        "src.core.devices.use_cases.commands.set_device_properties.set_device_properties",
        fake_set_device_properties,
    )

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
    proc_state = device.processors["main"]

    await trigger_processor_batch(
        rollout_state,
        device,
        proc_state,
        mock_node_service,
        mock_store,
        mock_mesh_service,
        event_log=mock_event_log,
    )

    events = mock_event_log.get_events(rollout_id)
    fail_events = [e for e in events if e.event_type == "device_trigger_failed"]
    assert len(fail_events) == 1
    assert "failed_properties" in fail_events[0].details


@pytest.mark.unit
def test_timeout_logs_event(mock_event_log: Any) -> None:
    """Processor timeout should record a device_timeout event."""
    rollout = Mock()
    rollout.rollout_id = "test-rollout"
    rollout.trigger_timeout_sec = 30
    rollout.stall_timeout_sec = 300
    rollout.max_retries = 3

    proc_state = ProcessorState(
        processor="main",
        target_version="2.0",
        status=ProcessorStatus.IN_PROGRESS,
    )
    proc_state.started_at = datetime.now(UTC) - timedelta(seconds=60)
    proc_state.last_progress_at = None

    device = Mock()
    device.node_id = "wp1"
    device.processors = {"main": proc_state}

    _check_processor_timeouts(rollout, device, event_log=mock_event_log)

    assert proc_state.status == ProcessorStatus.TIMED_OUT
    events = mock_event_log.get_events("test-rollout")
    timeout_events = [e for e in events if e.event_type == "device_timeout"]
    assert len(timeout_events) == 1
    assert timeout_events[0].details["processor"] == "main"
    assert timeout_events[0].details["timeout_type"] == "trigger"


@pytest.mark.unit
def test_retry_logs_event(mock_event_log: Any) -> None:
    """Retrying a failed processor should record a device_retry event."""
    rollout = Mock()
    rollout.rollout_id = "test-rollout"
    rollout.max_retries = 3

    proc_state = ProcessorState(
        processor="main",
        target_version="2.0",
        status=ProcessorStatus.TIMED_OUT,
    )
    proc_state.failure_type = "retryable"
    proc_state.retry_count = 0

    device = Mock()
    device.node_id = "wp1"
    device.processors = {"main": proc_state}

    _retry_failed_processors(rollout, device, event_log=mock_event_log)

    assert proc_state.status == ProcessorStatus.PENDING
    events = mock_event_log.get_events("test-rollout")
    retry_events = [e for e in events if e.event_type == "device_retry"]
    assert len(retry_events) == 1
    assert retry_events[0].details["attempt"] == 1
