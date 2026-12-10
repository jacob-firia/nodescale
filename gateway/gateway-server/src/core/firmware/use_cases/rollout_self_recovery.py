# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Apply a node's self-recovery report to its rollout state (rules/self_recovery.py)."""

from __future__ import annotations

import logging
from typing import Any

from src.core.firmware.constants import FwOtaState
from src.core.firmware.error_codes import FirmwareErrorCode
from src.core.firmware.firmware_state import DeviceRolloutState, ProcessorState, ProcessorStatus, RolloutState
from src.core.firmware.rules import version_matches
from src.core.firmware.rules.firmware_properties import get_firmware_properties
from src.core.firmware.rules.image_targets import IMAGE_TARGETS
from src.core.firmware.rules.self_recovery import SelfRecovery, awaiting_message, reverted_message, self_recovery_of
from src.core.shared.clock import now

log = logging.getLogger(__name__)


def apply_self_recovery(
    rollout: RolloutState,
    device: DeviceRolloutState,
    proc_state: ProcessorState,
    recovery: SelfRecovery,
    current_version: Any,
    event_log: Any = None,
) -> None:
    """Fail a reverted target for good, or hold one whose node awaits its previous core."""
    proc_state.last_reported_state = int(FwOtaState.ERROR)
    if recovery is SelfRecovery.REVERTED:
        proc_state.status = ProcessorStatus.FAILED
        proc_state.error_code = FirmwareErrorCode.NODE_REVERTED.value
        proc_state.error_message = reverted_message(proc_state.processor, proc_state.target_version, current_version)
        proc_state.failure_type = "non_retryable"
        proc_state.completed_at = now()
        proc_state.main_phase = None
        proc_state.is_rebooting = False
        proc_state.reboot_grace_entered_at = None
        proc_state.commit_sent_at = None
        proc_state.next_retry_at = None
        log.warning(
            "[%s] %s reverted by the node: v%s never confirmed, v%s reinstalled",
            device.node_id,
            proc_state.processor,
            proc_state.target_version,
            current_version,
        )
        if event_log:
            event_log.record(
                job_id=rollout.rollout_id,
                event_type="device_reverted",
                details={
                    "device_id": device.node_id,
                    "processor": proc_state.processor,
                    "target_version": proc_state.target_version,
                    "running_version": str(current_version),
                },
            )
        return

    if proc_state.error_code != FirmwareErrorCode.AWAITING_PREVIOUS.value:
        log.warning(
            "[%s] %s v%s never confirmed; the node is fetching its previous core",
            device.node_id,
            proc_state.processor,
            proc_state.target_version,
        )
        if event_log:
            event_log.record(
                job_id=rollout.rollout_id,
                event_type="device_awaiting_previous",
                details={
                    "device_id": device.node_id,
                    "processor": proc_state.processor,
                    "target_version": proc_state.target_version,
                },
            )
    proc_state.error_code = FirmwareErrorCode.AWAITING_PREVIOUS.value
    proc_state.error_message = awaiting_message(proc_state.processor, proc_state.target_version)
    # Held, not committing: no commit is sent to it, it takes no download or
    # commit slot, and each report it sends counts as activity, so the stall
    # timeout never fails a node that is waiting on the gateway's image.
    proc_state.main_phase = None
    proc_state.is_rebooting = False
    proc_state.reboot_grace_entered_at = None
    proc_state.commit_sent_at = None
    proc_state.last_progress_at = now()


def is_awaiting_previous(proc_state: ProcessorState) -> bool:
    """True for a target held while its node fetches its previous core."""
    return proc_state.status is ProcessorStatus.IN_PROGRESS and (
        proc_state.error_code == FirmwareErrorCode.AWAITING_PREVIOUS.value
    )


def reopen_on_self_recovery(
    rollout: RolloutState,
    device: DeviceRolloutState,
    proc_state: ProcessorState,
    node_data: dict[str, Any],
    event_log: Any = None,
) -> bool:
    """Reopen a completed self-applied target whose node then reverts, while the rollout is open.

    A new core that registers but never hears the radio chip reports the target
    version before its trial ends, so the gateway completes it; the node then
    puts its previous core back. Its later report fails the target (reverted)
    or holds it (awaiting its previous core) instead of leaving it completed.
    """
    if not IMAGE_TARGETS.applies_self(proc_state.processor) or proc_state.status is not ProcessorStatus.COMPLETED:
        return False
    fw_props = get_firmware_properties(proc_state.processor)
    raw_state = node_data.get(fw_props.state)
    reported_state = int(raw_state) if raw_state is not None else None
    recovery = self_recovery_of(proc_state.processor, reported_state, node_data.get(fw_props.error))
    if recovery is None:
        return False
    current_version = node_data.get(fw_props.current)
    if recovery is SelfRecovery.REVERTED and version_matches(current_version, float(proc_state.target_version)):
        return False  # still on the target: not this target's revert
    proc_state.status = ProcessorStatus.IN_PROGRESS
    proc_state.completed_at = None
    proc_state.current_version = str(current_version) if current_version is not None else None
    apply_self_recovery(rollout, device, proc_state, recovery, current_version, event_log)
    return True


def clear_awaiting(proc_state: ProcessorState) -> None:
    """A held target whose node reports something else again goes back to the usual rules."""
    if proc_state.error_code == FirmwareErrorCode.AWAITING_PREVIOUS.value:
        proc_state.error_code = None
        proc_state.error_message = None
