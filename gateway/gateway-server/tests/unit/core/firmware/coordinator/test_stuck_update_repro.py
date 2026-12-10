# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A stuck firmware update fails fast instead of reading as in progress.

A node that never starts its fetch (say, a file server that cannot serve over
IPv6) keeps reporting IDLE on the old version with no progress. Nothing in that
report is device activity, so ``last_progress_at`` stays unset and the fast 30s
trigger timeout fires, rather than the update looking healthy and "in progress"
for ~30 minutes. ``rollout_state_sync.py`` stamps ``last_progress_at`` only on
real activity. This test pins the stall's reported-property signature (fwMainSta
IDLE, fwMainCur stuck at the old version, fwMainPct=0) and asserts the processor
fails fast via the trigger arm.
"""

from datetime import timedelta
from typing import Any
from unittest.mock import Mock

import pytest

from src.core.firmware.constants import FwOtaState
from src.core.firmware.error_codes import FirmwareErrorCode
from src.core.firmware.firmware_state import ProcessorStatus
from src.core.firmware.use_cases.node_adapter import NodeSnapshot
from src.core.firmware.use_cases.rollout_orchestration import _check_processor_timeouts
from src.core.firmware.use_cases.rollout_state_sync import sync_device_state
from src.core.shared.clock import now
from tests.unit.core.firmware.coordinator.conftest import _seed_firmware_registry

# The stall: target 3.8, device stuck at the prior version.
_STALL_TARGET = "3.8"
_STALL_OLD_VERSION = 3.6


async def _arm_stall(
    coordinator: Any,
    mock_node_service: Any,
) -> tuple[Any, Any, Any]:
    """Build an IN_PROGRESS main rollout past the 30s trigger window, then seed
    the device's reported ``node`` data with the stall signature
    (fwMainSta IDLE, fwMainCur NOT advanced, fwMainPct=0).

    Returns (rollout_state, device, registry).
    """
    result = await coordinator.create_rollout(
        node_ids=["wp1"],
        firmware_targets={"main": _STALL_TARGET},
        stage_percentages=[100],
        auto_advance_stages=False,
        auto_pause_threshold=None,
        created_by="admin",
    )
    rollout_state = coordinator._active_rollouts[result["rollout_id"]]
    device = rollout_state.devices["wp1"]

    proc = device.processors["main"]
    proc.status = ProcessorStatus.IN_PROGRESS
    proc.started_at = now() - timedelta(seconds=31)  # past trigger_timeout_sec (30)
    proc.last_progress_at = None
    proc.target_acked = False

    mock_node_service.get_node_by_id = Mock(
        return_value=NodeSnapshot(node_id="wp1", device_id="wp1", online=True)
    )
    registry = _seed_firmware_registry(
        "wp1",
        node_data={
            "fwMainCur": _STALL_OLD_VERSION,  # never advanced toward 3.8
            "fwMainSet": float(_STALL_TARGET),  # gateway-owned goal, still set
            "fwMainPct": 0,  # never received a byte
            "fwMainSta": int(FwOtaState.IDLE),  # never started
        },
    )
    return rollout_state, device, registry


@pytest.mark.asyncio
async def test_stall_fails_fast(
    coordinator: Any,
    mock_node_service: Any,
) -> None:
    """The stall signature must NOT be treated as progress: last_progress_at
    stays None, so the 30s trigger timeout fires and the processor fails fast via
    the TRIGGER arm (error_code 'timeout_trigger') instead of masquerading as a
    healthy in-progress update."""
    rollout_state, device, registry = await _arm_stall(coordinator, mock_node_service)
    proc = device.processors["main"]

    await sync_device_state(rollout_state, device, mock_node_service, registry)

    # An IDLE report is neither an ack nor progress.
    assert proc.target_acked is False
    assert proc.last_progress_at is None

    _check_processor_timeouts(rollout_state, device)
    assert proc.status == ProcessorStatus.TIMED_OUT
    assert proc.error_code == FirmwareErrorCode.TIMEOUT_TRIGGER.value
