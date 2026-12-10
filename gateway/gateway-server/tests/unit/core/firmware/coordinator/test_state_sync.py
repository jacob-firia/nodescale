# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for device state synchronization."""

from datetime import timedelta
from typing import Any
from unittest.mock import Mock

import pytest

from src.core.firmware.constants import (
    BOOTLOADER_VERSION_SENTINEL,
    BOOTLOADER_WEDGE_TIMEOUT_SEC,
    FwOtaState,
)
from src.core.firmware.error_codes import FirmwareErrorCode
from src.core.firmware.firmware_state import MainPhase, ProcessorStatus
from src.core.firmware.use_cases.node_adapter import NodeSnapshot
from src.core.firmware.use_cases.rollout_state_sync import sync_device_state
from src.core.shared.bulk_jobs.event_log import EventLog
from src.core.shared.clock import now
from tests.unit.core.firmware.coordinator.conftest import _seed_firmware_registry


def _online_snapshot(node_id: str = "wp1") -> NodeSnapshot:
    return NodeSnapshot(node_id=node_id, device_id=node_id, online=True)


def _offline_snapshot(node_id: str) -> NodeSnapshot:
    return NodeSnapshot(node_id=node_id, device_id=node_id, online=False)


@pytest.mark.asyncio
async def test_sync_device_updates_from_node_properties(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """Test syncing device state from node firmware properties."""
    # Create rollout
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

    # Set main processor to IN_PROGRESS with batch_id
    device.processors["main"].status = ProcessorStatus.IN_PROGRESS
    device.processors["main"].batch_id = "fw-batch-123"

    # Override the adapter's snapshot and seed the registry with the device
    # reporting the target firmware version.
    mock_node_service.get_node_by_id = Mock(return_value=_online_snapshot("wp1"))
    registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwMainCur": 1.5,  # Updated to target version
            "fwMainSet": 1.5,
            "fwMainPct": 100,
        },
    )

    # Sync state
    await sync_device_state(
        rollout_state,
        device,
        mock_node_service,
        registry,
    )

    # Processor should be marked COMPLETED
    assert device.processors["main"].status == ProcessorStatus.COMPLETED
    assert device.processors["main"].progress_percent == 100


@pytest.mark.asyncio
async def test_sync_does_not_simulate_progress_for_offline_nodes(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """Test that sync does NOT simulate progress for offline nodes.

    Offline devices should stay at 0% — timeouts handle real failures.
    """
    # Override the adapter to return an offline snapshot
    mock_node_service.get_node_by_id = Mock(return_value=_offline_snapshot("offline-wp"))

    # Create rollout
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

    # Set processor to IN_PROGRESS
    device.processors["main"].status = ProcessorStatus.IN_PROGRESS
    device.processors["main"].progress_percent = 0

    # Sync should NOT simulate progress for offline device
    registry = _seed_firmware_registry("offline-wp")
    await sync_device_state(
        rollout_state,
        device,
        mock_node_service,
        registry,
    )

    # Progress should remain at 0
    assert device.processors["main"].progress_percent == 0
    assert device.processors["main"].status == ProcessorStatus.IN_PROGRESS


@pytest.mark.asyncio
async def test_sync_handles_missing_nodes(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """Test that sync handles missing nodes gracefully."""
    # Mock missing node
    mock_node_service.get_node_by_id = Mock(return_value=None)

    # Create rollout
    result = await coordinator.create_rollout(
        node_ids=["missing-wp"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["missing-wp"]

    # Sync should not crash (snapshot is None — returns early before registry lookup)
    registry = _seed_firmware_registry("missing-wp")
    await sync_device_state(
        rollout_state,
        device,
        mock_node_service,
        registry,
    )


@pytest.mark.asyncio
async def test_sync_does_not_simulate_when_online_node_has_no_firmware_activity(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """Test that sync does NOT simulate progress when online node shows no OTA progress.

    When a device reports 0% progress and no version match, the server must
    NOT fake progress. Timeouts will surface the real failure.
    """
    # Registry seeded with fwMainCur=1.0, fwMainPct=0 (no progress, version doesn't match target)
    registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwMainCur": 1.0,
            "fwMainSet": 1.0,
            "fwMainPct": 0,
            "fwCoprocCur": 2.0,
            "fwCoprocSet": 2.0,
            "fwCoprocPct": 0,
        },
    )

    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "2.0"},  # Target != current (1.0)
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]

    # Set processor to IN_PROGRESS (as if triggered)
    device.processors["main"].status = ProcessorStatus.IN_PROGRESS
    device.processors["main"].progress_percent = 0

    # Sync should apply the device-reported 0% directly — no simulation
    await sync_device_state(
        rollout_state,
        device,
        mock_node_service,
        registry,
    )

    # Progress should remain at 0 — no fake progress
    assert device.processors["main"].progress_percent == 0
    assert device.processors["main"].status == ProcessorStatus.IN_PROGRESS


@pytest.mark.asyncio
async def test_sync_clears_target_property_on_completion(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """When fwCoprocCur matches target, mark completed but don't clear target."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"coproc": "3.0"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]
    device.processors["coproc"].status = ProcessorStatus.IN_PROGRESS

    # Registry seeded with device reporting fwCoprocCur=3.0 (matches target)
    registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwCoprocCur": 3.0,
            "fwCoprocSet": 3.0,
            "fwCoprocPct": 100,
        },
    )
    mock_mesh_service.set_desired_property.reset_mock()

    await sync_device_state(
        rollout_state,
        device,
        mock_node_service,
        registry,
    )

    assert device.processors["coproc"].status == ProcessorStatus.COMPLETED
    # The device already cleared the target — sync should not write anything
    assert not mock_mesh_service.set_desired_property.called


@pytest.mark.asyncio
async def test_sync_acks_reported_downloading_without_rewriting(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """When the device reports DOWNLOADING (its ack), observe it but don't re-write — and
    don't treat the ack alone as progress (stall masking fix)."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"coproc": "3.0"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices["wp1"]
    device.processors["coproc"].status = ProcessorStatus.IN_PROGRESS

    # The device reports it is working on the request; its version does not match yet.
    registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwCoprocCur": 2.0,  # Doesn't match target 3.0
            "fwCoprocSet": 3.0,  # gateway-owned, never cleared by the device
            "fwCoprocPct": 0,
            "fwCoprocSta": int(FwOtaState.DOWNLOADING),
        },
    )
    mock_mesh_service.set_desired_property.reset_mock()

    assert device.processors["coproc"].last_progress_at is None
    assert device.processors["coproc"].target_acked is False

    # First sync — should detect the ack
    await sync_device_state(
        rollout_state,
        device,
        mock_node_service,
        registry,
    )

    # Ack is recorded (target_acked flips True), but the ack alone is not
    # treated as progress: fwCoprocCur=2.0 != target and fwCoprocPct=0 is no real activity,
    # so last_progress_at stays None — keeping the fast trigger timeout armed, so a
    # stall is not masked. The device still must not be re-written to.
    assert device.processors["coproc"].target_acked is True
    assert device.processors["coproc"].last_progress_at is None
    assert not mock_mesh_service.set_desired_property.called
    assert device.processors["coproc"].status == ProcessorStatus.IN_PROGRESS

    # Second sync — same state, ack already recorded, still no progress stamp.
    await sync_device_state(
        rollout_state,
        device,
        mock_node_service,
        registry,
    )

    assert device.processors["coproc"].last_progress_at is None


@pytest.mark.asyncio
async def test_sync_ack_stamps_progress_when_in_bootloader(
    coordinator: Any,
    mock_node_service: Any,
) -> None:
    """The ack treats the bootloader sentinel as real activity and DOES stamp
    last_progress_at — so the wedge watchdog still arms. Contrast with the ack
    at a normal version (test above), which must NOT stamp (stall masking fix)."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"coproc": "3.0"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_state = coordinator._active_rollouts[result["rollout_id"]]
    device = rollout_state.devices["wp1"]
    device.processors["coproc"].status = ProcessorStatus.IN_PROGRESS

    mock_node_service.get_node_by_id = Mock(return_value=_online_snapshot("wp1"))
    registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwCoprocCur": BOOTLOADER_VERSION_SENTINEL,  # entered bootloader = DFU started
            "fwCoprocSet": 3.0,
            "fwCoprocPct": 0,
            "fwCoprocSta": int(FwOtaState.DOWNLOADING),  # the ack
        },
    )

    await sync_device_state(rollout_state, device, mock_node_service, registry)

    proc = device.processors["coproc"]
    assert proc.target_acked is True
    assert proc.last_progress_at is not None  # sentinel arms the wedge clock


# ---------------------------------------------------------------------------
# Bootloader-wedge watchdog (gateway-only mitigation for the coprocessor OTA wedge).
#
# When the main SoC's coprocessor DFU state machine wedges before delivering
# the first dfu_chunk to the coprocessor's bootloader, the device reports
# fwCoprocCur=-101.0 (bootloader sentinel) and fwCoprocPct=0 indefinitely. The
# watchdog flags this as retryable so the existing auto-retry path can kick
# in fast, instead of waiting out stall_timeout_sec.
# ---------------------------------------------------------------------------


async def _setup_coproc_in_progress_with_ack(
    coordinator: Any,
    mock_node_service: Any,
    *,
    node_id: str = "wp1",
    target_version: str = "0.6",
    node_data: dict[str, Any] | None = None,
    last_progress_at_offset_sec: float | None = None,
    target_acked: bool = True,
) -> tuple[Any, Any, Any]:
    """Create a rollout, set coproc IN_PROGRESS with optional ack + progress timestamp.

    Returns (rollout_state, device, registry).
    """
    mock_node_service.get_node_by_id = Mock(return_value=_online_snapshot(node_id))

    result = await coordinator.create_rollout(
        node_ids=[node_id],
        firmware_targets={"coproc": target_version},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )

    rollout_id = result["rollout_id"]
    rollout_state = coordinator._active_rollouts[rollout_id]
    device = rollout_state.devices[node_id]

    proc = device.processors["coproc"]
    proc.status = ProcessorStatus.IN_PROGRESS
    proc.target_acked = target_acked
    if last_progress_at_offset_sec is not None:
        proc.last_progress_at = now() - timedelta(seconds=last_progress_at_offset_sec)

    registry = _seed_firmware_registry(node_id, node_data=node_data or {})
    return rollout_state, device, registry


@pytest.mark.asyncio
async def test_bootloader_wedge_detected_after_threshold(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """fwCoprocCur=-101 + fwCoprocPct=0 + acked + 90s elapsed -> FAILED with bootloader_wedge."""
    rollout_state, device, registry = await _setup_coproc_in_progress_with_ack(
        coordinator,
        mock_node_service,
        node_data={
            "fwCoprocCur": BOOTLOADER_VERSION_SENTINEL,
            "fwCoprocSet": 0.0,
            "fwCoprocPct": 0,
        },
        last_progress_at_offset_sec=BOOTLOADER_WEDGE_TIMEOUT_SEC + 30,  # 90s ago
    )

    await sync_device_state(rollout_state, device, mock_node_service, registry)

    proc = device.processors["coproc"]
    assert proc.status == ProcessorStatus.FAILED
    assert proc.error_code == FirmwareErrorCode.BOOTLOADER_WEDGE.value
    assert proc.failure_type == "retryable"
    assert proc.completed_at is not None
    assert proc.error_message is not None
    assert "bootloader" in proc.error_message.lower()


@pytest.mark.asyncio
async def test_bootloader_wedge_not_detected_below_threshold(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """Same wedge state but only 30s elapsed -> still IN_PROGRESS, no failure."""
    rollout_state, device, registry = await _setup_coproc_in_progress_with_ack(
        coordinator,
        mock_node_service,
        node_data={
            "fwCoprocCur": BOOTLOADER_VERSION_SENTINEL,
            "fwCoprocSet": 0.0,
            "fwCoprocPct": 0,
        },
        last_progress_at_offset_sec=30,  # below 60s threshold
    )

    await sync_device_state(rollout_state, device, mock_node_service, registry)

    proc = device.processors["coproc"]
    assert proc.status == ProcessorStatus.IN_PROGRESS
    assert proc.error_code is None
    assert proc.failure_type is None


@pytest.mark.asyncio
async def test_bootloader_wedge_not_detected_when_progress_advancing(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """fwCoprocCur=-101 but fwCoprocPct>0 means DFU is actually flowing -> no wedge."""
    rollout_state, device, registry = await _setup_coproc_in_progress_with_ack(
        coordinator,
        mock_node_service,
        node_data={
            "fwCoprocCur": BOOTLOADER_VERSION_SENTINEL,
            "fwCoprocSet": 0.0,
            "fwCoprocPct": 15,  # actively transferring
        },
        last_progress_at_offset_sec=BOOTLOADER_WEDGE_TIMEOUT_SEC + 30,
    )

    await sync_device_state(rollout_state, device, mock_node_service, registry)

    proc = device.processors["coproc"]
    assert proc.status == ProcessorStatus.IN_PROGRESS
    assert proc.error_code is None


@pytest.mark.asyncio
async def test_bootloader_wedge_not_detected_when_coproc_in_app_mode(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """fwCoprocCur is positive (app mode) -> no wedge regardless of progress."""
    rollout_state, device, registry = await _setup_coproc_in_progress_with_ack(
        coordinator,
        mock_node_service,
        node_data={
            "fwCoprocCur": 0.7,  # app mode
            "fwCoprocSet": 0.0,
            "fwCoprocPct": 0,
        },
        last_progress_at_offset_sec=BOOTLOADER_WEDGE_TIMEOUT_SEC + 30,
    )

    await sync_device_state(rollout_state, device, mock_node_service, registry)

    proc = device.processors["coproc"]
    assert proc.status == ProcessorStatus.IN_PROGRESS
    assert proc.error_code is None


@pytest.mark.asyncio
async def test_bootloader_wedge_not_detected_before_target_acked(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """target_acked=False means the device hasn't started yet -> no wedge."""
    rollout_state, device, registry = await _setup_coproc_in_progress_with_ack(
        coordinator,
        mock_node_service,
        node_data={
            "fwCoprocCur": BOOTLOADER_VERSION_SENTINEL,
            # IMPORTANT: keep fwCoprocSet != 0.0 so the ack block doesn't
            # auto-flip target_acked inside sync_device_state.
            "fwCoprocSet": 0.6,
            "fwCoprocPct": 0,
        },
        last_progress_at_offset_sec=BOOTLOADER_WEDGE_TIMEOUT_SEC + 30,
        target_acked=False,
    )

    await sync_device_state(rollout_state, device, mock_node_service, registry)

    proc = device.processors["coproc"]
    # Without target_acked, the watchdog must NOT fire.
    assert proc.status == ProcessorStatus.IN_PROGRESS
    assert proc.error_code is None


@pytest.mark.asyncio
async def test_bootloader_wedge_emits_audit_event(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """Watchdog firing records a device_bootloader_wedge_detected event."""
    rollout_state, device, registry = await _setup_coproc_in_progress_with_ack(
        coordinator,
        mock_node_service,
        node_data={
            "fwCoprocCur": BOOTLOADER_VERSION_SENTINEL,
            "fwCoprocSet": 0.0,
            "fwCoprocPct": 0,
        },
        last_progress_at_offset_sec=BOOTLOADER_WEDGE_TIMEOUT_SEC + 30,
    )

    event_log = EventLog()
    await sync_device_state(rollout_state, device, mock_node_service, registry, event_log)

    events = event_log.get_events(rollout_state.rollout_id)
    wedge_events = [e for e in events if e.event_type == "device_bootloader_wedge_detected"]
    assert len(wedge_events) == 1

    details = wedge_events[0].details
    assert details is not None
    assert details["device_id"] == device.node_id
    assert details["processor"] == "coproc"
    assert details["current_version"] == BOOTLOADER_VERSION_SENTINEL
    assert details["elapsed_sec"] >= BOOTLOADER_WEDGE_TIMEOUT_SEC


@pytest.mark.asyncio
async def test_rebooting_device_returns_with_target_version_completes(
    coordinator: Any,
    mock_node_service: Any,
) -> None:
    """A rebooting processor whose device returns reporting the target version
    completes, and the reboot/retry flags are cleared."""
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
    proc.target_acked = True
    proc.is_rebooting = True
    proc.reboot_grace_entered_at = now()
    proc.next_retry_at = now()

    mock_node_service.get_node_by_id = Mock(return_value=_online_snapshot("wp1"))
    registry = _seed_firmware_registry(
        "wp1",
        node_data={"fwMainCur": 1.5, "fwMainSet": 1.5, "fwMainPct": 100},
    )

    await sync_device_state(rollout_state, device, mock_node_service, registry)

    assert proc.status == ProcessorStatus.COMPLETED
    assert proc.is_rebooting is False
    assert proc.reboot_grace_entered_at is None
    assert proc.next_retry_at is None


# ---------------------------------------------------------------------------
# Main-SoC download-then-commit sub-phase transitions (main_phase). Only main holds
# an armed image; coproc applies eagerly and never gets a main_phase.
# ---------------------------------------------------------------------------


async def _main_in_progress(
    coordinator: Any,
    mock_node_service: Any,
    *,
    target: str = "1.5",
    main_phase: MainPhase | None = MainPhase.DOWNLOADING,
    node_data: dict[str, Any] | None = None,
) -> tuple[Any, Any, Any]:
    """Create a rollout with one main device IN_PROGRESS at the given main_phase."""
    mock_node_service.get_node_by_id = Mock(return_value=_online_snapshot("wp1"))
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": target},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_state = coordinator._active_rollouts[result["rollout_id"]]
    device = rollout_state.devices["wp1"]
    proc = device.processors["main"]
    proc.status = ProcessorStatus.IN_PROGRESS
    proc.main_phase = main_phase
    registry = _seed_firmware_registry("wp1", node_data=node_data or {})
    return rollout_state, device, registry


@pytest.mark.asyncio
async def test_main_arms_when_reported_armed(coordinator: Any, mock_node_service: Any) -> None:
    """fwMainSta ARMED on the old version transitions DOWNLOADING -> ARMED and holds
    (still IN_PROGRESS, not COMPLETED); the stall clock is restarted."""
    rollout_state, device, registry = await _main_in_progress(
        coordinator,
        mock_node_service,
        target="1.5",
        main_phase=MainPhase.DOWNLOADING,
        node_data={
            "fwMainCur": 1.0,
            "fwMainSet": 1.5,
            "fwMainPct": 100,
            "fwMainSta": int(FwOtaState.ARMED),
            "fwMainArm": 1.5,
        },
    )

    await sync_device_state(rollout_state, device, mock_node_service, registry)

    proc = device.processors["main"]
    assert proc.main_phase == MainPhase.ARMED
    assert proc.status == ProcessorStatus.IN_PROGRESS
    assert proc.last_progress_at is not None


@pytest.mark.asyncio
async def test_main_dearms_when_it_reports_downloading_again(coordinator: Any, mock_node_service: Any) -> None:
    """An ARMED node reporting DOWNLOADING (lost its image) reverts to DOWNLOADING so
    the re-download path and stall timeout apply again."""
    rollout_state, device, registry = await _main_in_progress(
        coordinator,
        mock_node_service,
        target="1.5",
        main_phase=MainPhase.ARMED,
        node_data={
            "fwMainCur": 1.0,
            "fwMainSet": 1.5,
            "fwMainPct": 40,
            "fwMainSta": int(FwOtaState.DOWNLOADING),
            "fwMainArm": 0.0,
        },
    )

    await sync_device_state(rollout_state, device, mock_node_service, registry)

    assert device.processors["main"].main_phase == MainPhase.DOWNLOADING


@pytest.mark.asyncio
async def test_main_armed_completes_and_clears_phase_when_target_applied(
    coordinator: Any, mock_node_service: Any
) -> None:
    """When an ARMED node reboots into the target version, it COMPLETEs and
    main_phase is cleared to None."""
    rollout_state, device, registry = await _main_in_progress(
        coordinator,
        mock_node_service,
        target="1.5",
        main_phase=MainPhase.ARMED,
        node_data={"fwMainCur": 1.5, "fwMainSet": 0.0, "fwMainPct": 100},
    )

    await sync_device_state(rollout_state, device, mock_node_service, registry)

    proc = device.processors["main"]
    assert proc.status == ProcessorStatus.COMPLETED
    assert proc.main_phase is None


@pytest.mark.asyncio
async def test_main_armed_suppresses_bootloader_wedge(coordinator: Any, mock_node_service: Any) -> None:
    """An armed/committing main at the bootloader sentinel must NOT be flagged as
    wedged — it is holding/rebooting by design."""
    rollout_state, device, registry = await _main_in_progress(
        coordinator,
        mock_node_service,
        target="1.5",
        main_phase=MainPhase.ARMED,
        node_data={"fwMainCur": BOOTLOADER_VERSION_SENTINEL, "fwMainSet": 0.0, "fwMainPct": 0},
    )
    proc = device.processors["main"]
    proc.target_acked = True
    proc.last_progress_at = now() - timedelta(seconds=BOOTLOADER_WEDGE_TIMEOUT_SEC + 30)

    await sync_device_state(rollout_state, device, mock_node_service, registry)

    # Wedge suppressed: still IN_PROGRESS, no failure recorded.
    assert proc.status == ProcessorStatus.IN_PROGRESS
    assert proc.error_code is None


@pytest.mark.asyncio
async def test_coproc_never_gets_main_phase(coordinator: Any, mock_node_service: Any) -> None:
    """coproc applies eagerly and must never be assigned a main_phase, even at 100%
    on a version that doesn't yet match the target."""
    mock_node_service.get_node_by_id = Mock(return_value=_online_snapshot("wp1"))
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"coproc": "3.0"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_state = coordinator._active_rollouts[result["rollout_id"]]
    device = rollout_state.devices["wp1"]
    device.processors["coproc"].status = ProcessorStatus.IN_PROGRESS
    registry = _seed_firmware_registry("wp1", node_data={"fwCoprocCur": 2.0, "fwCoprocSet": 0.0, "fwCoprocPct": 100})

    await sync_device_state(rollout_state, device, mock_node_service, registry)

    assert device.processors["coproc"].main_phase is None


@pytest.mark.asyncio
async def test_rebooting_device_returns_with_old_version_stays_in_progress(
    coordinator: Any,
    mock_node_service: Any,
) -> None:
    """A rebooting processor whose device returns reporting the OLD version
    clears reboot state and resumes IN_PROGRESS with a fresh stall window."""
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
    proc.target_acked = True
    proc.is_rebooting = True
    proc.reboot_grace_entered_at = now()

    mock_node_service.get_node_by_id = Mock(return_value=_online_snapshot("wp1"))
    registry = _seed_firmware_registry(
        "wp1",
        node_data={"fwMainCur": 1.0, "fwMainSet": 0.0, "fwMainPct": 85},
    )

    await sync_device_state(rollout_state, device, mock_node_service, registry)

    assert proc.status == ProcessorStatus.IN_PROGRESS
    assert proc.is_rebooting is False
    assert proc.reboot_grace_entered_at is None
    assert proc.last_progress_at is not None
