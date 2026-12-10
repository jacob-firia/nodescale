# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for rollout diagnostic handlers."""

from datetime import UTC, datetime
from unittest.mock import Mock

import pytest

from src.core.firmware.firmware_state import ProcessorState, ProcessorStatus
from src.core.firmware.use_cases.rollout_history_ring import RolloutHistoryRing
from src.core.observability.use_cases.diag_handlers import (
    handle_firmware_files,
    handle_rollout,
    handle_rollout_events,
    handle_rollout_progress,
    handle_rollouts,
    handle_twin_sync,
)


@pytest.mark.unit
def test_handle_rollouts_returns_summary() -> None:
    """rollouts command returns rollout summaries."""
    coordinator = Mock()
    coordinator._active_rollouts = {
        "r1": Mock(
            rollout_id="r1",
            status=Mock(value="active"),
            total_devices=5,
            devices_completed=2,
            devices_failed=1,
            devices_in_progress=2,
            current_stage=0,
            stages=[Mock()],
            created_at=datetime(2026, 3, 12, tzinfo=UTC),
        ),
    }
    coordinator._history_ring = RolloutHistoryRing(max_entries=10)

    result = handle_rollouts(coordinator)
    assert result["count"] == 1
    assert "r1" in result["rollouts"]
    assert result["rollouts"]["r1"]["status"] == "active"
    assert result["rollouts"]["r1"]["devices"]["total"] == 5
    assert "history" in result


@pytest.mark.unit
def test_handle_rollout_returns_device_details() -> None:
    """rollout <id> command returns per-device processor state."""
    proc = ProcessorState(
        processor="main",
        target_version="2.0",
        status=ProcessorStatus.IN_PROGRESS,
    )
    proc.current_version = "1.0"
    proc.progress_percent = 45
    proc.error_code = None
    proc.error_message = None

    device = Mock()
    device.node_id = "wp1"
    device.overall_status = ProcessorStatus.IN_PROGRESS
    device.processors = {"main": proc}

    rollout = Mock()
    rollout.rollout_id = "r1"
    rollout.status = Mock(value="active")
    rollout.devices = {"wp1": device}
    rollout.total_devices = 1

    coordinator = Mock()
    coordinator._active_rollouts = {"r1": rollout}

    result = handle_rollout(coordinator, "r1")
    assert "wp1" in result["devices"]
    wp1 = result["devices"]["wp1"]
    assert wp1["processors"]["main"]["status"] == "in_progress"
    assert wp1["processors"]["main"]["progress_percent"] == 45


@pytest.mark.unit
def test_handle_rollout_not_found() -> None:
    """rollout <id> with unknown ID returns error."""
    coordinator = Mock()
    coordinator._active_rollouts = {}
    coordinator._history_ring = RolloutHistoryRing(max_entries=10)

    result = handle_rollout(coordinator, "nonexistent")
    assert "error" in result


@pytest.mark.unit
def test_handle_rollouts_none_coordinator() -> None:
    """rollouts with no coordinator returns error."""
    result = handle_rollouts(None)
    assert "error" in result


@pytest.mark.unit
def test_handle_firmware_files_returns_file_info() -> None:
    """firmware-files command returns file sizes and checksums."""
    provider = Mock()
    provider.get_available_versions.side_effect = lambda p: {
        "main": ["0.1", "0.2"],
        "coproc": ["0.2"],
    }.get(p, [])
    provider.get_firmware_size.side_effect = lambda p, v: {
        ("main", "0.1"): 262144,
        ("main", "0.2"): 278528,
        ("coproc", "0.2"): 131072,
    }.get((p, v))
    provider.get_firmware_path.return_value = None  # Path not available in test

    result = handle_firmware_files(provider)
    assert result["count"] == 3
    # Check that 84% byte offset is calculated
    main_01 = next(f for f in result["files"] if f["processor"] == "main" and f["version"] == "0.1")
    assert main_01["size_bytes"] == 262144
    assert main_01["offset_at_84pct"] == int(262144 * 0.84)


@pytest.mark.unit
def test_handle_firmware_files_none_provider() -> None:
    """firmware-files with no provider returns error."""
    result = handle_firmware_files(None)
    assert "error" in result


@pytest.mark.unit
def test_handle_rollout_progress_returns_samples() -> None:
    """rollout-progress returns progress time series."""
    proc = ProcessorState(
        processor="main",
        target_version="0.1",
        status=ProcessorStatus.IN_PROGRESS,
    )
    now = datetime(2026, 3, 12, 18, 0, 0, tzinfo=UTC)
    proc.progress_samples.append((now, 0))
    proc.progress_samples.append((now, 25))
    proc.progress_samples.append((now, 50))
    proc.progress_samples.append((now, 84))
    proc.progress_samples.append((now, 84))

    device = Mock()
    device.node_id = "wp1"
    device.processors = {"main": proc}

    rollout = Mock()
    rollout.rollout_id = "r1"
    rollout.devices = {"wp1": device}

    coordinator = Mock()
    coordinator._active_rollouts = {"r1": rollout}

    # Full per-processor series is gated behind --device=<id> (summary by
    # default bounds the response on large fleets — see fix #2).
    result = handle_rollout_progress(coordinator, "r1", ["--device=wp1"])
    assert "wp1" in result["devices"]
    samples = result["devices"]["wp1"]["main"]["samples"]
    assert len(samples) == 5
    assert samples[-1]["progress"] == 84
    # Timestamps are ISO-8601 (.isoformat()), not str(datetime).
    assert samples[-1]["time"] == "2026-03-12T18:00:00+00:00"


from src.core.shared.bulk_jobs.event_log import EventLog  # noqa: E402
from src.mesh.features_desc import NODE_SET


@pytest.mark.unit
def test_handle_rollout_events_returns_events() -> None:
    """rollout-events returns audit trail for a rollout."""
    event_log = EventLog(max_events=100)
    event_log.record(
        job_id="r1",
        event_type="device_trigger_sent",
        details={"device_id": "wp1", "processor": "main"},
    )
    event_log.record(
        job_id="r1",
        event_type="device_timeout",
        details={
            "device_id": "wp1",
            "processor": "main",
            "error_code": "timeout_stall",
        },
    )
    event_log.record(
        job_id="r2",
        event_type="rollout_created",
        details={"node_count": 3},
    )

    coordinator = Mock()
    coordinator._event_log = event_log

    result = handle_rollout_events(coordinator, "r1")
    assert result["count"] == 2
    assert result["events"][0]["event_type"] == "device_trigger_sent"
    assert result["events"][1]["event_type"] == "device_timeout"


@pytest.mark.unit
def test_handle_rollout_events_none_coordinator() -> None:
    """rollout-events with no coordinator returns error."""
    result = handle_rollout_events(None, "r1")
    assert "error" in result


@pytest.mark.unit
def test_handle_twin_sync_returns_sync_state() -> None:
    """twin-sync returns property sync states for a node."""
    # PropertySyncState is a dataclass — mock it with matching fields
    main_state = Mock()
    main_state.desired = 0.1
    main_state.sync_status = Mock()
    main_state.sync_status.name = "SYNCED"
    main_state.queued_at = 1741802400.0  # epoch float
    main_state.sent_at = 1741802405.0
    main_state.error_message = None

    coproc_state = Mock()
    coproc_state.desired = 0.1
    coproc_state.sync_status = Mock()
    coproc_state.sync_status.name = "PENDING"
    coproc_state.queued_at = 1741802400.0
    coproc_state.sent_at = None
    coproc_state.error_message = None

    node = Mock()
    node.mac = "AA:BB:CC:DD:EE:FF"
    # TransportNodeProxy exposes get_all_property_sync_states() as a public method
    node.get_all_property_sync_states.return_value = {
        NODE_SET: {
            "fwMainSet": main_state,
            "fwCoprocSet": coproc_state,
        }
    }

    mesh_service = Mock()
    mesh_service.get_discovered_nodes.return_value = [node]

    result = handle_twin_sync(mesh_service, "AA:BB:CC:DD:EE:FF")
    assert NODE_SET in result
    assert result[NODE_SET]["fwMainSet"]["sync_status"] == "SYNCED"
    assert result[NODE_SET]["fwCoprocSet"]["sync_status"] == "PENDING"


@pytest.mark.unit
def test_handle_twin_sync_node_not_found() -> None:
    """twin-sync with unknown MAC returns error."""
    mesh_service = Mock()
    mesh_service.get_discovered_nodes.return_value = []

    result = handle_twin_sync(mesh_service, "AA:BB:CC:DD:EE:FF")
    assert "error" in result
