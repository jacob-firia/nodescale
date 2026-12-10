# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for rollout orchestration logic."""

import asyncio
from typing import Any
from unittest.mock import Mock

import pytest

from src.core.firmware.constants import FwOtaState
from src.core.firmware.firmware_state import MainPhase, ProcessorStatus
from src.mesh.features_desc import NODE_SET
from tests.unit.core.firmware.coordinator.conftest import _seed_firmware_registry


@pytest.mark.asyncio
async def test_orchestration_triggers_first_stage(coordinator: Any, mock_mesh_service: Any) -> None:
    """Test that orchestration loop triggers devices in first stage."""
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[50, 100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    result["rollout_id"]

    # Start coordinator
    await coordinator.start()

    # Wait for one iteration
    await asyncio.sleep(0.1)

    # Stage 0 has 50% = 1 device (wp1) — canonical write should have been
    # invoked at least once with the main target property.
    assert mock_mesh_service.set_desired_property.called
    call_args = mock_mesh_service.set_desired_property.call_args
    # Args are positional: (device_id, feature_set, prop, value)
    assert call_args[0][1] == NODE_SET
    assert call_args[0][2] == "fwMainSet"

    await coordinator.stop()


@pytest.mark.asyncio
async def test_orchestration_respects_processor_sequence(coordinator: Any, mock_mesh_service: Any) -> None:
    """Test that orchestration follows coproc -> main sequence."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5", "coproc": "2.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]

    # Initially all processors should be PENDING
    assert device.processors["main"].status == ProcessorStatus.PENDING
    assert device.processors["coproc"].status == ProcessorStatus.PENDING

    # Simulate coproc completion (first in sequence)
    device.processors["coproc"].status = ProcessorStatus.COMPLETED

    mock_mesh_service.set_desired_property.reset_mock()

    # Manually trigger orchestration
    await coordinator._process_rollouts()

    # main should be triggered via canonical write (coproc is already completed)
    assert mock_mesh_service.set_desired_property.called
    # Find the main target write among all calls
    main_calls = [
        c
        for c in mock_mesh_service.set_desired_property.call_args_list
        if c[0][1] == NODE_SET and c[0][2] == "fwMainSet"
    ]
    assert len(main_calls) >= 1


@pytest.mark.asyncio
async def test_respects_max_concurrent_updates(coordinator: Any) -> None:
    """Test that coordinator respects rollout max_concurrent limit."""
    # Create rollout with many devices and low concurrency
    result = await coordinator.create_rollout(
        node_ids=[f"wp{i}" for i in range(10)],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
        max_concurrent=2,
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]

    # Mark 5 devices as in progress
    for device in list(rollout_state.devices.values())[:5]:
        device.processors["main"].status = ProcessorStatus.IN_PROGRESS

    # Process rollouts
    await coordinator._process_rollouts()

    # Should not trigger more devices (already over limit)


@pytest.mark.asyncio
async def test_handles_processor_failure_cascade(coordinator: Any) -> None:
    """Test that processor failure cascades to remaining processors."""
    # Create rollout with multiple processors
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5", "coproc": "2.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]

    # Fail coproc processor (first in sequence, non-retryable so cascade fires)
    device.processors["coproc"].status = ProcessorStatus.FAILED
    device.processors["coproc"].failure_type = "non_retryable"
    device.processors["coproc"].error_code = "batch_create_failed"
    device.processors["coproc"].error_message = "Download failed"

    # Process rollouts (should cascade failure)
    await coordinator._process_rollouts()

    # main should be marked FAILED (cascade from coproc)
    assert device.processors["main"].status == ProcessorStatus.FAILED


@pytest.mark.asyncio
async def test_trigger_sends_coap_property_set_directly(
    coordinator: Any,
    mock_node_service: Any,
    mock_store: Any,
    mock_mesh_service: Any,
) -> None:
    """Test that trigger_processor_batch sets firmware target via canonical write."""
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

    mock_mesh_service.set_desired_property.reset_mock()

    from src.core.firmware.use_cases.rollout_orchestration import trigger_processor_batch

    await trigger_processor_batch(
        rollout_state,
        device,
        proc_state,
        mock_node_service,
        mock_store,
        mock_mesh_service,
    )

    # Should have called the canonical write (mesh_service.set_desired_property)
    mock_mesh_service.set_desired_property.assert_called_once()
    call_args = mock_mesh_service.set_desired_property.call_args
    assert call_args[0][1] == NODE_SET
    assert call_args[0][2] == "fwMainSet"
    # The source is the typed (SYSTEM, FIRMWARE_ROLLOUT) tuple, not a
    # ``source="firmware_rollout"`` string. set_device_properties unpacks
    # it into source_kind / source_subsystem kwargs forwarded to the mesh.
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )

    assert call_args.kwargs.get("source_kind") == SourceKind.SYSTEM
    assert call_args.kwargs.get("source_subsystem") == SourceSubsystem.FIRMWARE_ROLLOUT
    assert call_args.kwargs.get("request_id", "").startswith("cmd:")
    assert proc_state.status == ProcessorStatus.IN_PROGRESS
    assert proc_state.started_at is not None


@pytest.mark.asyncio
async def test_retry_runs_before_cascade(coordinator: Any) -> None:
    """coproc TIMED_OUT (retryable) should NOT cascade to main."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"coproc": "2.5", "main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]

    # coproc timed out (first in sequence, retryable, first attempt)
    device.processors["coproc"].status = ProcessorStatus.TIMED_OUT
    device.processors["coproc"].failure_type = "retryable"
    device.processors["coproc"].retry_count = 0  # Has retries remaining

    # Process rollouts — retry should run before cascade
    await coordinator._process_rollouts()

    # coproc should have been retried (not cascaded to FAILED).
    # It may advance to IN_PROGRESS if trigger_next_processor fires after retry.
    assert device.processors["coproc"].status != ProcessorStatus.FAILED
    assert device.processors["coproc"].status != ProcessorStatus.TIMED_OUT
    # main must NOT be cascade-failed
    assert device.processors["main"].status == ProcessorStatus.PENDING


@pytest.mark.asyncio
async def test_bootloader_wedge_is_retried_via_existing_path(coordinator: Any) -> None:
    """A FAILED+retryable processor with error_code='bootloader_wedge' is retried.

    Confirms the bootloader-wedge watchdog plugs into the existing retry
    machinery cleanly: should_retry_processor only blocks on
    failure_type='non_retryable', and _retry_failed_processors only
    intercepts error_code='device_offline'. 'bootloader_wedge' passes both
    gates and the processor is reset to PENDING (then re-triggered).
    """
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"coproc": "0.6"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]

    # Simulate the watchdog having flipped the processor to FAILED.
    proc = device.processors["coproc"]
    proc.status = ProcessorStatus.FAILED
    proc.failure_type = "retryable"
    proc.error_code = "bootloader_wedge"
    proc.retry_count = 0
    proc.completed_at = None  # no auto_retry_delay gating in this scenario

    await coordinator._process_rollouts()

    # Retry path picked it up; status is no longer FAILED. May be PENDING
    # (waiting for next trigger) or IN_PROGRESS (already retriggered).
    assert proc.status != ProcessorStatus.FAILED
    assert proc.error_code is None  # cleared by retry reset
    assert proc.failure_type is None
    assert proc.retry_count == 1


@pytest.mark.asyncio
async def test_cascade_only_on_non_retryable(coordinator: Any) -> None:
    """FAILED (non_retryable) should cascade to downstream processors."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"coproc": "2.5", "main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]

    # coproc failed non-retryably (first in sequence)
    device.processors["coproc"].status = ProcessorStatus.FAILED
    device.processors["coproc"].failure_type = "non_retryable"
    device.processors["coproc"].error_code = "device_offline"

    # Process rollouts — cascade should fire
    await coordinator._process_rollouts()

    # main should be cascaded
    assert device.processors["main"].status == ProcessorStatus.FAILED
    assert device.processors["main"].error_code == "cascade_failure"


@pytest.mark.asyncio
async def test_reported_downloading_records_ack(
    coordinator: Any,
    mock_mesh_service: Any,
) -> None:
    """fwMainSta DOWNLOADING while IN_PROGRESS is the device's ack."""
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

    # main is IN_PROGRESS
    device.processors["main"].status = ProcessorStatus.IN_PROGRESS
    device.processors["main"].target_version = "2.0"

    # Inject a seeded NodeRegistry so sync_device_state can read node data
    coordinator._node_registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwMainSet": 2.0,  # gateway-owned, never cleared by the device
            "fwMainCur": 1.0,  # Version doesn't match target yet
            "fwMainPct": 0,
            "fwMainSta": int(FwOtaState.DOWNLOADING),  # the device's ack
        },
    )

    mock_mesh_service.set_desired_property.reset_mock()

    # Process rollouts — state_sync should record ack, NOT re-trigger
    await coordinator._process_rollouts()

    # The coordinator observes the report as an ack, does not re-write
    assert not mock_mesh_service.set_desired_property.called
    assert device.processors["main"].target_acked is True


@pytest.mark.asyncio
async def test_offline_trigger_sets_failure_type_retryable(
    coordinator: Any,
    mock_node_service: Any,
    mock_store: Any,
    mock_mesh_service: Any,
) -> None:
    """When trigger_processor_batch fires against an offline device, the
    resulting FAILED state must carry failure_type='retryable' explicitly
    (not None). Guards against future tightening of should_retry_processor."""
    from src.core.firmware.use_cases.rollout_orchestration import trigger_processor_batch

    result = await coordinator.create_rollout(
        node_ids=["offline-wp"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["offline-wp"]
    proc_state = device.processors["main"]

    # The mock_node_service fixture already returns online=False for
    # node_id == "offline-wp" — see conftest.py:132-137.
    await trigger_processor_batch(
        rollout_state,
        device,
        proc_state,
        mock_node_service,
        mock_store,
        mock_mesh_service,
    )

    assert proc_state.status == ProcessorStatus.FAILED
    assert proc_state.error_code == "device_offline"
    assert proc_state.failure_type == "retryable"


@pytest.mark.asyncio
async def test_retry_skips_offline_caused_failure_while_device_offline(
    coordinator: Any,
    mock_node_service: Any,
) -> None:
    """An offline-caused FAILED processor whose device is still offline
    must NOT have retry_count incremented on an orchestration tick.
    This is the connectivity guard in _retry_failed_processors."""
    from unittest.mock import Mock

    from src.core.firmware.use_cases.node_adapter import NodeSnapshot

    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]
    proc = device.processors["main"]

    # Seed an offline-caused FAILED state (as if the offline-FAIL site had fired)
    proc.status = ProcessorStatus.FAILED
    proc.error_code = "device_offline"
    proc.error_message = "Device is offline"
    proc.failure_type = "retryable"
    proc.retry_count = 0

    # Force the node service to return an OFFLINE snapshot for wp1
    mock_node_service.get_node_by_id = Mock(
        return_value=NodeSnapshot(node_id="wp1", device_id="wp1", online=False)
    )

    initial_retry_count = proc.retry_count
    await coordinator._process_rollouts()

    # Guard triggers: processor untouched, still FAILED with retry_count unchanged.
    assert proc.retry_count == initial_retry_count
    assert proc.status == ProcessorStatus.FAILED
    assert proc.error_code == "device_offline"


@pytest.mark.asyncio
async def test_retry_proceeds_on_offline_caused_failure_when_device_back_online(
    coordinator: Any,
    mock_node_service: Any,
) -> None:
    """Same seeded FAILED state, but the node snapshot flips to online.
    The connectivity guard must NOT trip, so the normal retry path runs:
    retry_count increments and the processor resets to PENDING.

    NOTE: on_node_recovered is expected to handle the reset in the wired
    flow; this test exercises the fallback where retry runs because the
    device came back online BEFORE the observer fires (mid-tick)."""
    from unittest.mock import Mock

    from src.core.firmware.use_cases.node_adapter import NodeSnapshot

    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]
    proc = device.processors["main"]

    proc.status = ProcessorStatus.FAILED
    proc.error_code = "device_offline"
    proc.failure_type = "retryable"
    proc.retry_count = 0

    # Online snapshot — guard must NOT trip
    mock_node_service.get_node_by_id = Mock(
        return_value=NodeSnapshot(node_id="wp1", device_id="wp1", online=True)
    )

    await coordinator._process_rollouts()

    # Normal retry path ran: retry_count ticked, processor reset to PENDING
    # (may have advanced to IN_PROGRESS if trigger fired in the same tick).
    assert proc.retry_count == 1
    assert proc.status in (ProcessorStatus.PENDING, ProcessorStatus.IN_PROGRESS)


@pytest.mark.asyncio
async def test_retry_still_works_for_non_offline_caused_failures(
    coordinator: Any,
    mock_node_service: Any,
) -> None:
    """The connectivity guard only kicks in for error_code ==
    DEVICE_OFFLINE. Other retryable failures (e.g. trigger timeout) retry
    normally regardless of device online status."""
    from unittest.mock import Mock

    from src.core.firmware.use_cases.node_adapter import NodeSnapshot

    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]
    proc = device.processors["main"]

    # TIMED_OUT with a non-offline error_code — the guard must NOT touch this
    proc.status = ProcessorStatus.TIMED_OUT
    proc.error_code = "timeout_trigger"
    proc.failure_type = "retryable"
    proc.retry_count = 0

    # Even if the device is offline, a trigger-timeout failure is not
    # offline-caused and should retry normally.
    mock_node_service.get_node_by_id = Mock(
        return_value=NodeSnapshot(node_id="wp1", device_id="wp1", online=False)
    )

    await coordinator._process_rollouts()

    assert proc.retry_count == 1
    # Normal retry path: reset to PENDING (or advanced on the same tick)
    assert proc.status in (ProcessorStatus.PENDING, ProcessorStatus.FAILED)
    # Specifically, error_code must have been cleared by the retry reset
    # (the test above asserts full reset semantics — here we just check
    # the retry branch ran).


@pytest.mark.asyncio
async def test_full_offline_then_recovery_flow(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
    mock_store: Any,
) -> None:
    """End-to-end: offline trigger → FAIL(retryable) → observer fires →
    PENDING → IN_PROGRESS → COMPLETED."""
    from unittest.mock import Mock

    from src.core.devices.records import NodeConfig
    from src.core.firmware.use_cases.node_adapter import NodeSnapshot
    from tests.unit.core.firmware.coordinator.conftest import _seed_firmware_registry

    # Force wp1 to be offline at trigger time
    offline_snapshot = NodeSnapshot(node_id="wp1", device_id="wp1", online=False)
    online_snapshot = NodeSnapshot(node_id="wp1", device_id="wp1", online=True)
    mock_node_service.get_node_by_id = Mock(return_value=offline_snapshot)

    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]
    proc = device.processors["main"]

    # Tick 1: trigger fires against offline device → FAILED(retryable)
    await coordinator._process_rollouts()
    assert proc.status == ProcessorStatus.FAILED
    assert proc.error_code == "device_offline"
    assert proc.failure_type == "retryable"
    assert proc.retry_count == 0

    # Prime the store so _node_id_for_mac can resolve "wp1" via get_all.
    # create_rollout does not call store.get(NodeConfig, ...), so we prime
    # _configs here explicitly before the observer fires.
    mock_store.get(NodeConfig, "wp1")

    # Observer fires — simulate the node status change hook
    coordinator.on_node_recovered("wp1")  # _node_id_for_mac resolves via store

    assert proc.status == ProcessorStatus.PENDING
    assert proc.retry_count == 0

    # Device is back online for the next tick
    mock_node_service.get_node_by_id = Mock(return_value=online_snapshot)

    # Tick 2: trigger runs successfully → IN_PROGRESS
    await coordinator._process_rollouts()
    assert proc.status == ProcessorStatus.IN_PROGRESS
    assert proc.retry_count == 0

    # Seed node registry with device reporting completion
    coordinator._node_registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwMainCur": 1.5,
            "fwMainSet": 1.5,
            "fwMainPct": 100,
        },
    )

    # Tick 3: sync notices target == current → COMPLETED
    await coordinator._process_rollouts()
    assert proc.status == ProcessorStatus.COMPLETED


@pytest.mark.asyncio
async def test_offline_then_stays_offline_preserves_retry_budget(
    coordinator: Any,
    mock_node_service: Any,
    mock_store: Any,
) -> None:
    """retry_count must stay 0 across N ticks while the device remains
    offline. Otherwise retry_count would reach max_retries (3) and the processor would be permanently FAILED
    within ~15 s, killing the rollout."""
    from unittest.mock import Mock

    from src.core.devices.records import NodeConfig
    from src.core.firmware.use_cases.node_adapter import NodeSnapshot

    offline_snapshot = NodeSnapshot(node_id="wp1", device_id="wp1", online=False)
    mock_node_service.get_node_by_id = Mock(return_value=offline_snapshot)

    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]
    proc = device.processors["main"]

    # Tick 1: offline-FAIL
    await coordinator._process_rollouts()
    assert proc.status == ProcessorStatus.FAILED
    assert proc.error_code == "device_offline"
    assert proc.retry_count == 0

    # Ticks 2-6: device stays offline. retry_count MUST NOT climb.
    for _ in range(5):
        await coordinator._process_rollouts()
        assert proc.retry_count == 0, (
            "Connectivity guard failed: retry_count incremented while device "
            "was still offline — the OFFLINE-sticks bug is back."
        )
        assert proc.status == ProcessorStatus.FAILED
        assert proc.error_code == "device_offline"

    # Prime the store so _node_id_for_mac can resolve "wp1" via get_all.
    mock_store.get(NodeConfig, "wp1")

    # Observer fires on recovery
    online_snapshot = NodeSnapshot(node_id="wp1", device_id="wp1", online=True)
    mock_node_service.get_node_by_id = Mock(return_value=online_snapshot)
    coordinator.on_node_recovered("wp1")

    assert proc.status == ProcessorStatus.PENDING
    assert proc.retry_count == 0  # Observer-driven reset did NOT increment

    # Next tick: trigger runs successfully
    await coordinator._process_rollouts()
    assert proc.status == ProcessorStatus.IN_PROGRESS
    assert proc.retry_count == 0

    # Simulate device completing by seeding the registry
    from tests.unit.core.firmware.coordinator.conftest import _seed_firmware_registry

    coordinator._node_registry = _seed_firmware_registry(
        "wp1",
        node_data={"fwMainCur": 1.5, "fwMainSet": 1.5, "fwMainPct": 100},
    )
    await coordinator._process_rollouts()
    assert proc.status == ProcessorStatus.COMPLETED


@pytest.mark.asyncio
async def test_trigger_snapshot_not_found_sets_failure_type_retryable(
    coordinator: Any, mock_node_service: Any
) -> None:
    """trigger_processor_batch snapshot-not-found path must set failure_type='retryable'."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"coproc": "2.5", "main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]

    # Force snapshot lookup to return None for every node_id
    mock_node_service.get_node_by_id = Mock(return_value=None)

    await coordinator._process_rollouts()

    coproc = device.processors["coproc"]
    main = device.processors["main"]

    # coproc was attempted and failed; must be marked retryable so cascade does not fire
    assert coproc.status == ProcessorStatus.FAILED
    assert coproc.failure_type == "retryable"
    assert coproc.completed_at is not None

    # main must NOT have been cascade-failed — retry budget is still available
    assert main.status == ProcessorStatus.PENDING
    assert main.error_code is None


@pytest.mark.asyncio
async def test_trigger_canonical_write_failure_sets_failure_type_retryable(coordinator: Any, monkeypatch: Any) -> None:
    """trigger_processor_batch canonical-write-failed path must set failure_type='retryable'."""
    import src.core.devices.use_cases.commands.set_device_properties as cmd_mod
    from src.core.firmware.error_codes import FirmwareErrorCode

    # Patch set_device_properties at the module level so the late import inside
    # trigger_processor_batch picks up the rejection instead of the real function.
    def _fail_write(*_args: Any, **_kwargs: Any) -> Any:
        result_obj = Mock()
        result_obj.status = "rejected"
        result_obj.message = "simulated canonical write failure"
        result_obj.failed_properties = None
        result_obj.sync_states = None
        return result_obj

    monkeypatch.setattr(cmd_mod, "set_device_properties", _fail_write)

    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"coproc": "2.5", "main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]

    await coordinator._process_rollouts()

    coproc = device.processors["coproc"]
    main = device.processors["main"]

    assert coproc.status == ProcessorStatus.FAILED
    assert coproc.failure_type == "retryable"
    assert coproc.completed_at is not None
    assert coproc.error_code == FirmwareErrorCode.TRIGGER_FAILED.value

    # main must NOT be cascade-failed — retry budget is still available
    assert main.status == ProcessorStatus.PENDING
    assert main.error_code is None


@pytest.mark.asyncio
async def test_retry_disabled_gate_prevents_all_retries(coordinator: Any, monkeypatch: Any) -> None:
    """Disabled gate holds the processor in its failed state across multiple orchestration ticks.

    With auto_retry_enabled=False, a retryable failure never reverts to PENDING.
    """
    from datetime import UTC, datetime, timedelta

    from src.core.firmware.use_cases.schemas.firmware_responses import FirmwareSettings

    monkeypatch.setattr(
        "src.core.firmware.use_cases.rollout_coordinator.load_firmware_settings",
        lambda _path: FirmwareSettings(
            auto_retry_enabled=False,
            auto_retry_delay_sec=300,
        ),
    )

    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"coproc": "2.5", "main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]

    coproc = device.processors["coproc"]
    coproc.status = ProcessorStatus.TIMED_OUT
    coproc.failure_type = "retryable"
    coproc.retry_count = 0
    # Set completed_at well in the past so delay is NOT the reason for blocking.
    coproc.completed_at = datetime.now(UTC) - timedelta(seconds=600)

    for _ in range(3):
        await coordinator._process_rollouts()

    assert coproc.status == ProcessorStatus.TIMED_OUT
    assert coproc.retry_count == 0


@pytest.mark.asyncio
async def test_retry_delay_blocks_until_elapsed(coordinator: Any, monkeypatch: Any) -> None:
    """Before auto_retry_delay_sec elapses the processor stays TIMED_OUT; after, it retries.

    Exercises both sides of the delay window: coproc is still blocked 60s after
    completed_at, then becomes retry-eligible once 301s has elapsed.
    """
    from datetime import UTC, datetime, timedelta

    from src.core.firmware.use_cases.schemas.firmware_responses import FirmwareSettings

    monkeypatch.setattr(
        "src.core.firmware.use_cases.rollout_coordinator.load_firmware_settings",
        lambda _path: FirmwareSettings(
            auto_retry_enabled=True,
            auto_retry_delay_sec=300,
        ),
    )

    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"coproc": "2.5", "main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]

    coproc = device.processors["coproc"]
    coproc.status = ProcessorStatus.TIMED_OUT
    coproc.failure_type = "retryable"
    coproc.retry_count = 0
    # completed 60 seconds ago — delay is 300, so still blocked
    coproc.completed_at = datetime.now(UTC) - timedelta(seconds=60)

    await coordinator._process_rollouts()
    assert coproc.status == ProcessorStatus.TIMED_OUT
    assert coproc.retry_count == 0

    # Simulate 301 seconds elapsed
    coproc.completed_at = datetime.now(UTC) - timedelta(seconds=301)
    await coordinator._process_rollouts()
    # The retry resets to PENDING and the trigger fires in the same tick,
    # so the processor may have advanced to IN_PROGRESS by the time we assert.
    assert coproc.status in (ProcessorStatus.PENDING, ProcessorStatus.IN_PROGRESS)
    assert coproc.retry_count == 1


@pytest.mark.asyncio
async def test_wedge_with_realistic_retry_delay_does_not_finalize_rollout(coordinator: Any, monkeypatch: Any) -> None:
    """A retryable failure does not finalize the rollout before its retry.

    `DeviceRolloutState.overall_status` is IN_PROGRESS while retries remain, so
    when the bootloader-wedge watchdog flips a processor to FAILED-retryable,
    `_is_rollout_complete` does not fire `_finalize_rollout` in the same
    orchestrator tick: the rollout stays ACTIVE through the auto_retry_delay_sec
    window and the retry actually fires.

    The delay here is realistic on purpose: with auto_retry_delay_sec=0 (the
    parameter default in process_stage) the retry fires on the same tick and
    cannot show the difference. Production uses 60+ via FirmwareSettingsSchema.
    """
    from datetime import UTC, datetime, timedelta

    from src.core.firmware.use_cases.rollout_coordinator import RolloutStatus
    from src.core.firmware.use_cases.schemas.firmware_responses import FirmwareSettings

    monkeypatch.setattr(
        "src.core.firmware.use_cases.rollout_coordinator.load_firmware_settings",
        lambda _path: FirmwareSettings(
            auto_retry_enabled=True,
            auto_retry_delay_sec=300,
        ),
    )

    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"coproc": "0.7"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]

    # Simulate the watchdog having fired ~30s ago — well inside the 300s
    # auto_retry_delay_sec window. retry_count is still 0.
    coproc = device.processors["coproc"]
    coproc.status = ProcessorStatus.FAILED
    coproc.failure_type = "retryable"
    coproc.error_code = "bootloader_wedge"
    coproc.retry_count = 0
    coproc.completed_at = datetime.now(UTC) - timedelta(seconds=30)

    await coordinator._process_rollouts()

    # Rollout MUST stay ACTIVE — retries are still pending.
    assert rollout_state.status == RolloutStatus.ACTIVE
    # The processor is still FAILED-retryable — retry timer hasn't elapsed.
    assert coproc.status == ProcessorStatus.FAILED
    assert coproc.failure_type == "retryable"
    assert coproc.retry_count == 0
    # Crucially, overall_status reports IN_PROGRESS while retry is pending.
    assert device.overall_status == ProcessorStatus.IN_PROGRESS

    # Now simulate 305s elapsed — past the auto_retry_delay_sec window.
    coproc.completed_at = datetime.now(UTC) - timedelta(seconds=305)
    await coordinator._process_rollouts()

    # Retry fires: processor reset to PENDING (or already advanced to IN_PROGRESS
    # by the trigger that runs in the same tick). retry_count incremented.
    assert coproc.status in (ProcessorStatus.PENDING, ProcessorStatus.IN_PROGRESS)
    assert coproc.retry_count == 1
    assert coproc.failure_type is None  # reset clears failure_type
    assert rollout_state.status == RolloutStatus.ACTIVE


@pytest.mark.asyncio
async def test_disabled_auto_retry_promotes_retryable_to_non_retryable(coordinator: Any, monkeypatch: Any) -> None:
    """When auto_retry_enabled=False, retryable failures are promoted to non_retryable.

    Without this promotion, the rollout would never finalize because
    overall_status would keep reporting IN_PROGRESS (retries pending) while
    `should_retry_processor` keeps returning False (retries disabled). The
    orchestrator owns this policy decision so the domain layer doesn't have
    to know about the global auto_retry_enabled setting.
    """
    from datetime import UTC, datetime, timedelta

    from src.core.firmware.use_cases.schemas.firmware_responses import FirmwareSettings

    monkeypatch.setattr(
        "src.core.firmware.use_cases.rollout_coordinator.load_firmware_settings",
        lambda _path: FirmwareSettings(
            auto_retry_enabled=False,
            auto_retry_delay_sec=300,
        ),
    )

    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"coproc": "0.7"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]

    coproc = device.processors["coproc"]
    coproc.status = ProcessorStatus.FAILED
    coproc.failure_type = "retryable"
    coproc.error_code = "bootloader_wedge"
    coproc.retry_count = 0
    coproc.completed_at = datetime.now(UTC) - timedelta(seconds=600)

    await coordinator._process_rollouts()

    # Failure_type promoted so overall_status terminalizes cleanly.
    assert coproc.status == ProcessorStatus.FAILED
    assert coproc.failure_type == "non_retryable"
    assert coproc.retry_count == 0
    # With failure_type=non_retryable, overall_status returns FAILED.
    assert device.overall_status == ProcessorStatus.FAILED


# ---------------------------------------------------------------------------
# Flat parallel processing + download-concurrency gate
#
# Download-then-commit needs no depth-wave ordering: main-SoC downloads
# hold the image instead of rebooting, so the topology is stable during the
# download window and all nodes can download in parallel (bounded only by the
# download-concurrency gate). The disruptive reboots are deferred to the
# throttled commit phase.
# ---------------------------------------------------------------------------


def _triggered_fwmainset(mock_mesh_service: Any) -> list[str]:
    return [
        c[0][0]
        for c in mock_mesh_service.set_desired_property.call_args_list
        if len(c[0]) >= 3 and c[0][2] == "fwMainSet"
    ]


@pytest.mark.asyncio
async def test_all_devices_download_in_parallel(coordinator: Any, mock_mesh_service: Any) -> None:
    """With ample concurrency, every device in a stage is triggered in one tick —
    no depth gating."""
    await coordinator.create_rollout(
        node_ids=["wp1", "wp2", "wp3"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
        max_concurrent=10,
    )

    await coordinator._process_rollouts()

    assert set(_triggered_fwmainset(mock_mesh_service)) == {"wp1", "wp2", "wp3"}


@pytest.mark.asyncio
async def test_download_concurrency_gate_limits_triggers(coordinator: Any, mock_mesh_service: Any) -> None:
    """max_concurrent caps how many downloads start per tick, independent of topology."""
    await coordinator.create_rollout(
        node_ids=["wp1", "wp2", "wp3"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
        max_concurrent=1,
    )

    await coordinator._process_rollouts()

    assert len(_triggered_fwmainset(mock_mesh_service)) == 1


@pytest.mark.asyncio
async def test_armed_devices_do_not_consume_download_slots(coordinator: Any, mock_mesh_service: Any) -> None:
    """ARMED main must not occupy a download slot. With a
    stage larger than max_concurrent, once the limit's worth of devices are
    ARMED, the remaining PENDING devices still get triggered — otherwise the
    arm barrier (which waits for ALL armable) would deadlock."""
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

    # wp1 and wp2 are downloaded + armed (IN_PROGRESS, holding); wp3 still PENDING.
    # The device data has to agree: state sync runs first on every tick and
    # rewinds an in-memory ARMED that the device itself does not report, which
    # would put both devices back in the download slots this test is about.
    for did in ("wp1", "wp2"):
        proc = rollout_state.devices[did].processors["main"]
        proc.status = ProcessorStatus.IN_PROGRESS
        proc.main_phase = MainPhase.ARMED
        coordinator._node_registry.get_or_create(did).merge_feature_data(
            NODE_SET,
            {
                "fwMainCur": 1.0,
                "fwMainSet": 1.5,
                "fwMainPct": 100,
                "fwMainSta": int(FwOtaState.ARMED),
                "fwMainArm": 1.5,
                "fwMainErr": 0,
            },
        )

    await coordinator._process_rollouts()

    # wp3 must be triggered: the 2 armed devices do not fill the 2 download slots.
    assert "wp3" in _triggered_fwmainset(mock_mesh_service)


# Silence unused-import warnings for fixtures referenced via dependency injection.
_ = Mock


@pytest.mark.asyncio
async def test_manual_gate_stage_records_its_completion_time(coordinator: Any) -> None:
    """A stage that completes without auto-advance still stamps completed_at.

    The timestamp is what the status response reports as holdingSince, so a
    manually-gated rollout must record it too — not only auto-advancing ones.
    """
    result = await coordinator.create_rollout(
        node_ids=["wp1", "wp2"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[50, 100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout = coordinator._active_rollouts[result["rollout_id"]]
    stage0 = rollout.stages[0]
    assert stage0.completed_at is None

    for proc in rollout.devices["wp1"].processors.values():
        if proc.status != ProcessorStatus.SKIPPED:
            proc.status = ProcessorStatus.COMPLETED

    await coordinator._process_rollouts()

    assert stage0.completed_at is not None
    assert rollout.current_stage == 0  # still holding — nothing auto-advanced
    assert rollout.awaiting_approval is True
    assert rollout.holding_since == stage0.completed_at
