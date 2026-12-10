# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""State sync driven by firmware-reported OTA state (fwMainSta/fwCoprocSta).

The device reports what it is doing; the fw*set goal properties are
gateway-owned and must never be observed changing device-side. A node that
reports no fw*sta key gives no ack and no phase: a cleared fw*set or a
progress value alone is not read as either.
"""

from typing import Any
from unittest.mock import Mock

import pytest

from src.core.firmware.constants import FwOtaError, FwOtaState
from src.core.firmware.error_codes import FirmwareErrorCode
from src.core.firmware.firmware_state import MainPhase, ProcessorStatus
from src.core.firmware.use_cases.node_adapter import NodeSnapshot
from src.core.firmware.use_cases.rollout_state_sync import sync_device_state
from src.mesh.features_desc import NODE_SET
from tests.unit.core.firmware.coordinator.conftest import _seed_firmware_registry


def _online_snapshot(node_id: str = "wp1") -> NodeSnapshot:
    return NodeSnapshot(node_id=node_id, device_id=node_id, online=True)


async def _make_in_progress_rollout(
    coordinator: Any,
    mock_node_service: Any,
    *,
    processor: str = "main",
    target: str = "1.5",
) -> tuple[Any, Any]:
    """Create a rollout with one IN_PROGRESS processor on wp1."""
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={processor: target},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_state = coordinator._active_rollouts[result["rollout_id"]]
    device = rollout_state.devices["wp1"]
    device.processors[processor].status = ProcessorStatus.IN_PROGRESS
    mock_node_service.get_node_by_id = Mock(return_value=_online_snapshot("wp1"))
    return rollout_state, device


@pytest.mark.asyncio
async def test_full_main_lifecycle_from_reported_states(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """DOWNLOADING → ARMED → COMMITTING → completed, with fwMainSet constant.

    The device never changes fwMainSet — every step reports the same target —
    and the gateway derives ack, phase, and completion from fwMainSta alone.
    """
    rollout_state, device = await _make_in_progress_rollout(coordinator, mock_node_service)
    proc = device.processors["main"]
    registry = _seed_firmware_registry("wp1")
    node = registry.get("wp1")

    steps = [
        # Each step: the reported fwMainSta, fwMainPct and fwMainCur, then the phase they map to.
        (FwOtaState.DOWNLOADING, 40, 1.0, MainPhase.DOWNLOADING),
        (FwOtaState.ARMED, 100, 1.0, MainPhase.ARMED),
        (FwOtaState.COMMITTING, 100, 1.0, MainPhase.COMMITTING),
    ]
    for sta, pct, cur, expected_phase in steps:
        node.merge_feature_data(
            NODE_SET,
            {
                "fwMainCur": cur,
                "fwMainSet": 1.5,  # constant throughout — never cleared by the device
                "fwMainPct": pct,
                "fwMainSta": int(sta),
                "fwMainArm": 1.5 if sta >= FwOtaState.ARMED else 0.0,
                "fwMainErr": 0,
            },
        )
        await sync_device_state(rollout_state, device, mock_node_service, registry)
        assert proc.status == ProcessorStatus.IN_PROGRESS
        assert proc.main_phase == expected_phase
        assert proc.target_acked is True
        # The goal on the device is still the gateway's write, untouched.
        assert node.get_feature_data(NODE_SET)["fwMainSet"] == 1.5

    # Reboot into the new version: fresh boot reports IDLE with cur == target.
    node.merge_feature_data(
        NODE_SET,
        {"fwMainCur": 1.5, "fwMainSet": 1.5, "fwMainPct": 0, "fwMainSta": int(FwOtaState.IDLE), "fwMainArm": 0.0},
    )
    await sync_device_state(rollout_state, device, mock_node_service, registry)
    assert proc.status == ProcessorStatus.COMPLETED
    assert proc.main_phase is None
    assert proc.progress_percent == 100


@pytest.mark.asyncio
async def test_reported_downloading_acks_without_target_clear(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """target_acked comes from the reported state; fwMainSet == target throughout."""
    rollout_state, device = await _make_in_progress_rollout(coordinator, mock_node_service)
    proc = device.processors["main"]
    registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwMainCur": 1.0,
            "fwMainSet": 1.5,  # NOT cleared — new firmware never writes it
            "fwMainPct": 5,
            "fwMainSta": int(FwOtaState.DOWNLOADING),
        },
    )
    await sync_device_state(rollout_state, device, mock_node_service, registry)
    assert proc.target_acked is True


@pytest.mark.asyncio
async def test_without_fwmainsta_a_cleared_target_is_no_ack(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """No fwMainSta key: a cleared fwMainSet and a full fwMainPct infer nothing."""
    rollout_state, device = await _make_in_progress_rollout(coordinator, mock_node_service)
    proc = device.processors["main"]
    registry = _seed_firmware_registry(
        "wp1",
        node_data={"fwMainCur": 1.0, "fwMainSet": 0.0, "fwMainPct": 100},
    )
    await sync_device_state(rollout_state, device, mock_node_service, registry)
    assert proc.target_acked is False
    assert proc.main_phase is None


@pytest.mark.asyncio
async def test_reported_error_fails_retryable_with_mapped_code(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """fwMainSta=ERROR fails the attempt with the fw*err reason mapped at the boundary."""
    rollout_state, device = await _make_in_progress_rollout(coordinator, mock_node_service)
    proc = device.processors["main"]
    registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwMainCur": 1.0,
            "fwMainSet": 1.5,
            "fwMainPct": 0,
            "fwMainSta": int(FwOtaState.ERROR),
            "fwMainErr": int(FwOtaError.VERIFY_FAILED),
        },
    )
    await sync_device_state(rollout_state, device, mock_node_service, registry)
    assert proc.status == ProcessorStatus.FAILED
    assert proc.failure_type == "retryable"
    assert proc.error_code == FirmwareErrorCode.DEVICE_REJECTED.value
    assert proc.error_message is not None
    assert "verify_failed" in proc.error_message


@pytest.mark.asyncio
async def test_stale_error_does_not_refail_after_retry(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """A retried attempt must not burn on the device's stale ERROR report.

    The firmware holds ERROR until its own holdoff lets it re-attempt; only
    the ERROR *transition* (non-ERROR -> ERROR) fails the gateway attempt.
    """
    rollout_state, device = await _make_in_progress_rollout(coordinator, mock_node_service)
    proc = device.processors["main"]
    registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwMainCur": 1.0,
            "fwMainSet": 1.5,
            "fwMainPct": 0,
            "fwMainSta": int(FwOtaState.ERROR),
            "fwMainErr": int(FwOtaError.TFTP_ERROR),
        },
    )
    node = registry.get("wp1")

    # First sight: transition into ERROR — attempt fails.
    await sync_device_state(rollout_state, device, mock_node_service, registry)
    assert proc.status == ProcessorStatus.FAILED

    # Orchestrator retries: back to IN_PROGRESS; device still reports the
    # SAME stale ERROR — must NOT re-fail.
    proc.status = ProcessorStatus.IN_PROGRESS
    proc.error_code = None
    await sync_device_state(rollout_state, device, mock_node_service, registry)
    assert proc.status == ProcessorStatus.IN_PROGRESS

    # Firmware re-attempts (DOWNLOADING), then fails again — a fresh
    # transition, so the attempt fails again.
    node.merge_feature_data(NODE_SET, {"fwMainSta": int(FwOtaState.DOWNLOADING), "fwMainPct": 10})
    await sync_device_state(rollout_state, device, mock_node_service, registry)
    assert proc.status == ProcessorStatus.IN_PROGRESS
    node.merge_feature_data(NODE_SET, {"fwMainSta": int(FwOtaState.ERROR), "fwMainPct": 0})
    await sync_device_state(rollout_state, device, mock_node_service, registry)
    assert proc.status == ProcessorStatus.FAILED


@pytest.mark.asyncio
async def test_coproc_reported_error_maps_rpc_failure(
    coordinator: Any,
    mock_node_service: Any,
    mock_mesh_service: Any,
) -> None:
    """coproc DFU RPC failure surfaces as BOOTLOADER_WEDGE with the raw reason kept."""
    rollout_state, device = await _make_in_progress_rollout(
        coordinator, mock_node_service, processor="coproc", target="2.5"
    )
    proc = device.processors["coproc"]
    registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwCoprocCur": 2.0,
            "fwCoprocSet": 2.5,
            "fwCoprocPct": 0,
            "fwCoprocSta": int(FwOtaState.ERROR),
            "fwCoprocErr": int(FwOtaError.COPROC_RPC_FAILED),
        },
    )
    await sync_device_state(rollout_state, device, mock_node_service, registry)
    assert proc.status == ProcessorStatus.FAILED
    assert proc.error_code == FirmwareErrorCode.BOOTLOADER_WEDGE.value
    assert proc.error_message is not None
    assert "coproc_rpc_failed" in proc.error_message
