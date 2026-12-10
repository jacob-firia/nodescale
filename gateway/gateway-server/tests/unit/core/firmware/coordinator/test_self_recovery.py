# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A node's self-recovery report, as the rollout reads it (rules/self_recovery.py)."""

from typing import Any
from unittest.mock import Mock

import pytest

from src.core.firmware.constants import FwOtaError, FwOtaState
from src.core.firmware.error_codes import FirmwareErrorCode, map_fw_ota_error
from src.core.firmware.firmware_state import MainPhase, ProcessorStatus
from src.core.firmware.rules.self_recovery import SelfRecovery, self_recovery_of
from src.core.firmware.use_cases.node_adapter import NodeSnapshot
from src.core.firmware.use_cases.rollout_orchestration import _check_processor_timeouts, count_devices_downloading
from src.core.firmware.use_cases.rollout_state_builder import rebuild_processor_state
from src.core.firmware.use_cases.rollout_state_sync import sync_device_state
from src.core.shared.clock import now
from src.mesh.features_desc import NODE_SET
from tests.unit.core.firmware.coordinator.conftest import _seed_firmware_registry


async def _rollout(coordinator: Any, mock_node_service: Any, status: ProcessorStatus) -> tuple[Any, Any]:
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": "1.5"},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout = coordinator._active_rollouts[result["rollout_id"]]
    device = rollout.devices["wp1"]
    device.processors["main"].status = status
    snapshot = NodeSnapshot(node_id="wp1", device_id="wp1", online=True)
    mock_node_service.get_node_by_id = Mock(return_value=snapshot)
    return rollout, device


def _report(cur: float, sta: FwOtaState, err: FwOtaError = FwOtaError.NONE) -> dict[str, Any]:
    return {
        "fwMainCur": cur,
        "fwMainSet": 1.5,
        "fwMainPct": 0,
        "fwMainSta": int(sta),
        "fwMainArm": 0.0,
        "fwMainErr": int(err),
    }


@pytest.mark.parametrize(
    ("processor", "sta", "err", "expected"),
    [
        ("main", FwOtaState.ERROR, FwOtaError.REVERTED, SelfRecovery.REVERTED),
        ("main", FwOtaState.ERROR, FwOtaError.REVERT_PENDING, SelfRecovery.AWAITING_PREVIOUS),
        ("main", FwOtaState.ERROR, FwOtaError.TFTP_ERROR, None),
        ("main", FwOtaState.IDLE, FwOtaError.REVERTED, None),
        ("coproc", FwOtaState.ERROR, FwOtaError.REVERTED, None),
    ],
)
def test_self_recovery_is_read_from_a_main_error_report(
    processor: str, sta: FwOtaState, err: FwOtaError, expected: SelfRecovery | None
) -> None:
    assert self_recovery_of(processor, int(sta), int(err)) is expected


def test_the_new_errors_map_to_their_codes() -> None:
    assert map_fw_ota_error(int(FwOtaError.REVERTED))[0] is FirmwareErrorCode.NODE_REVERTED
    assert map_fw_ota_error(int(FwOtaError.REVERT_PENDING))[0] is FirmwareErrorCode.AWAITING_PREVIOUS
    assert map_fw_ota_error(int(FwOtaError.SIGNATURE_REFUSED))[0] is FirmwareErrorCode.SIGNATURE_REFUSED


def _report_to(registry: Any, mac: str, report: dict[str, Any]) -> None:
    """Merge a node report into the seeded node, as a poll does."""
    node = registry.get(mac)
    assert node is not None, f"{mac} is seeded"
    node.merge_feature_data(NODE_SET, report)


@pytest.mark.asyncio
async def test_a_reverted_node_fails_the_target_for_good(
    coordinator: Any, mock_node_service: Any, mock_mesh_service: Any
) -> None:
    rollout, device = await _rollout(coordinator, mock_node_service, ProcessorStatus.IN_PROGRESS)
    proc = device.processors["main"]
    proc.main_phase = MainPhase.COMMITTING
    proc.commit_sent_at = now()
    registry = _seed_firmware_registry("wp1")
    _report_to(registry, "wp1", _report(1.0, FwOtaState.ERROR, FwOtaError.REVERTED))

    await sync_device_state(rollout, device, mock_node_service, registry)

    assert proc.status is ProcessorStatus.FAILED
    assert proc.failure_type == "non_retryable"
    assert proc.error_code == FirmwareErrorCode.NODE_REVERTED.value
    assert "reverted by the node" in proc.error_message
    assert "v1.5" in proc.error_message
    assert "v1.0" in proc.error_message
    assert proc.main_phase is None
    assert proc.commit_sent_at is None
    assert device.overall_status is ProcessorStatus.FAILED  # no retry is coming


@pytest.mark.asyncio
async def test_a_node_awaiting_its_previous_core_is_held(
    coordinator: Any, mock_node_service: Any, mock_mesh_service: Any
) -> None:
    rollout, device = await _rollout(coordinator, mock_node_service, ProcessorStatus.IN_PROGRESS)
    proc = device.processors["main"]
    proc.main_phase = MainPhase.COMMITTING
    proc.is_rebooting = False
    registry = _seed_firmware_registry("wp1")
    # On the new core (its version matches the target), fetching the old one back.
    _report_to(registry, "wp1", _report(1.5, FwOtaState.ERROR, FwOtaError.REVERT_PENDING))

    await sync_device_state(rollout, device, mock_node_service, registry)

    assert proc.status is ProcessorStatus.IN_PROGRESS  # not completed on the version
    assert proc.error_code == FirmwareErrorCode.AWAITING_PREVIOUS.value
    assert proc.main_phase is None  # never ARMED: no commit is sent to it
    assert count_devices_downloading(rollout) == 0

    proc.last_progress_at = proc.started_at = now().replace(year=2000)  # long past the stall timeout
    _check_processor_timeouts(rollout, device)
    assert proc.status is ProcessorStatus.IN_PROGRESS

    # Confirmed late: the node reports normally again on the new core.
    _report_to(registry, "wp1", _report(1.5, FwOtaState.IDLE))
    await sync_device_state(rollout, device, mock_node_service, registry)
    assert proc.status is ProcessorStatus.COMPLETED
    assert proc.error_code is None


@pytest.mark.asyncio
async def test_a_completed_target_whose_node_then_reverts_is_failed(
    coordinator: Any, mock_node_service: Any, mock_mesh_service: Any
) -> None:
    rollout, device = await _rollout(coordinator, mock_node_service, ProcessorStatus.COMPLETED)
    proc = device.processors["main"]
    registry = _seed_firmware_registry("wp1")
    _report_to(registry, "wp1", _report(1.0, FwOtaState.ERROR, FwOtaError.REVERTED))

    await sync_device_state(rollout, device, mock_node_service, registry)

    assert proc.status is ProcessorStatus.FAILED
    assert proc.error_code == FirmwareErrorCode.NODE_REVERTED.value


@pytest.mark.asyncio
async def test_a_completed_target_stays_completed_on_another_error(
    coordinator: Any, mock_node_service: Any, mock_mesh_service: Any
) -> None:
    rollout, device = await _rollout(coordinator, mock_node_service, ProcessorStatus.COMPLETED)
    proc = device.processors["main"]
    registry = _seed_firmware_registry("wp1")
    _report_to(registry, "wp1", _report(1.5, FwOtaState.ERROR, FwOtaError.TFTP_ERROR))

    await sync_device_state(rollout, device, mock_node_service, registry)

    assert proc.status is ProcessorStatus.COMPLETED


@pytest.mark.parametrize(
    ("report", "expected"),
    [
        (_report(1.0, FwOtaState.ERROR, FwOtaError.REVERTED), (ProcessorStatus.IN_PROGRESS, None)),
        (_report(1.5, FwOtaState.ERROR, FwOtaError.REVERT_PENDING), (ProcessorStatus.IN_PROGRESS, None)),
        (_report(1.5, FwOtaState.IDLE), (ProcessorStatus.COMPLETED, None)),
    ],
    ids=["reverted", "awaiting", "done"],
)
def test_a_restart_rebuilds_a_recovering_node_without_re_triggering(
    report: dict[str, Any], expected: tuple[ProcessorStatus, MainPhase | None]
) -> None:
    assert rebuild_processor_state("main", report, 1.5) == expected
