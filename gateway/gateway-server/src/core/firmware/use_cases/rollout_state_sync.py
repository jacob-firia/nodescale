# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Device state synchronization from node properties."""

import logging
from datetime import datetime
from typing import Any

from src.core.firmware.constants import (
    BOOTLOADER_VERSION_SENTINEL,
    BOOTLOADER_WEDGE_TIMEOUT_SEC,
    COMMIT_REARM_DELAY_SEC,
    FwOtaState,
)
from src.core.firmware.error_codes import FirmwareErrorCode, map_fw_ota_error
from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    MainPhase,
    ProcessorState,
    ProcessorStatus,
    RolloutState,
)
from src.core.firmware.rules import has_real_firmware_activity, version_matches
from src.core.firmware.rules.firmware_properties import FirmwareProperties, get_firmware_properties
from src.core.firmware.rules.image_targets import IMAGE_TARGETS, processor_sequence
from src.core.firmware.rules.self_recovery import self_recovery_of
from src.core.firmware.use_cases.device_readability import (
    UnreadableReason,
    read_device_node_data,
)
from src.core.firmware.use_cases.rollout_app import is_app, sync_app_processor
from src.core.firmware.use_cases.rollout_self_recovery import (
    apply_self_recovery,
    clear_awaiting,
    reopen_on_self_recovery,
)
from src.core.shared.clock import now

log = logging.getLogger(__name__)


def _label(processor: str) -> str:
    target = IMAGE_TARGETS.get(processor)
    return target.label if target is not None else processor.upper()


def _reported_since(node: Any, marker: datetime | None) -> bool:
    """True when the device has been heard from after ``marker``.

    ``marker`` is a moment the gateway acted (today: the commit write). A report
    the device sent before that moment cannot say anything about what it did
    after it, so it must not be allowed to re-decide the phase. ``None`` marker
    means nothing is pending, so any data is admissible.
    """
    if marker is None:
        return True
    last_seen = node.connectivity.last_seen
    if last_seen is None:
        return False
    return last_seen > marker.timestamp()


def _may_re_arm(proc_state: ProcessorState) -> bool:
    """True when a COMMITTING self-applied target may fall back to ARMED for another commit.

    A node found back on the old version needs another commit, but at rejoin
    cadence rather than orchestration cadence, so a commit the firmware keeps
    refusing cannot become a write loop. Measured from the commit itself where that is known,
    and from the last observed activity for state rebuilt after a restart.
    """
    anchor = proc_state.commit_sent_at or proc_state.last_progress_at
    if anchor is None:
        return True
    return (now() - anchor).total_seconds() >= COMMIT_REARM_DELAY_SEC


def _main_phase_from_report(
    *,
    reported_state: int,
    proc_state: ProcessorState,
    node_data: dict[str, Any],
    fw_props: FirmwareProperties,
    target_version: float,
) -> MainPhase | None:
    """Decide the self-applied target's sub-phase from one *fresh* device report.

    The device reports what it is doing (the target's state property) and what
    it is holding (its armed property); this maps that pair onto the phase, which then drives the commit
    barrier. Two readings are not a plain state-map lookup:

    * ARMED while we believe we are COMMITTING means the commit did not take —
      the node rebooted before consuming the commit word, or the write was lost. That
      calls for another commit, rate-limited by ``_may_re_arm``.
    * IDLE while the armed version still equals the target means the image is verified and
      held even though the node reports no activity — the gateway lost its own
      rollout state (restart) rather than the node losing the image. Phase ARMED
      so the commit barrier fires; re-triggering the download would be wrong,
      and the firmware would refuse it anyway (it holds the image armed).
    """
    armed_prop = fw_props.armed
    armed_version = node_data.get(armed_prop) if armed_prop else None
    holds_target_image = armed_version is not None and version_matches(armed_version, target_version)

    if reported_state == FwOtaState.ARMED or (reported_state == FwOtaState.IDLE and holds_target_image):
        if proc_state.main_phase == MainPhase.COMMITTING and not _may_re_arm(proc_state):
            return MainPhase.COMMITTING  # hold; the commit may still be landing
        return MainPhase.ARMED
    if reported_state == FwOtaState.COMMITTING:
        return MainPhase.COMMITTING
    if reported_state == FwOtaState.DOWNLOADING:
        return MainPhase.DOWNLOADING
    # IDLE without a held image, and ERROR, carry no sub-phase. A node that
    # rebooted mid-hold lands here and re-downloads on its own (the goal is NV
    # on the node), re-entering DOWNLOADING on a later report.
    return None


async def sync_device_state(  # noqa: C901
    rollout: RolloutState,
    device: DeviceRolloutState,
    node_adapter: Any,
    node_registry: Any,
    event_log: Any = None,
) -> None:
    """Sync device processor states from node firmware properties.

    Reads device-reported firmware data and applies it directly.
    No simulation — if devices don't report progress, timeouts handle it.

    Args:
        rollout: Rollout state
        device: Device state
        node_adapter: FirmwareNodeAdapter for snapshot lookups
        node_registry: NodeRegistry for canonical aggregate reads
        event_log: Optional event log
    """
    # The five-condition readability check, shared with the trigger path so
    # the two cannot drift apart.
    # The subtlest of the five: a node inside an expected-down
    # window (the post-install reboot after a commit) is not polled at all and is
    # deliberately still reported ONLINE, so every value on hand is the snapshot
    # taken *before* it rebooted. Acting on it would re-decide a phase the
    # device has already left. Nothing is admissible until the node speaks again.
    reading = read_device_node_data(device.node_id, node_adapter, node_registry)
    # The reason itself, not `readable` (which is `reason is None`): mypy
    # narrows the variable but cannot see through the property.
    unreadable_because = reading.unreadable_because
    if unreadable_because is not None:
        if unreadable_because is UnreadableReason.NODE_NOT_FOUND:
            log.warning("Node %s not found, cannot sync state", device.node_id)
        else:
            log.debug(
                "Node %s not readable (%s), skipping sync",
                device.node_id,
                unreadable_because.value,
            )
        return

    node = reading.node
    node_data = reading.node_data
    if node is None or node_data is None:
        # A readable reading carries both (DeviceReading); this says so to the
        # type checker and keeps a reading that broke that promise from syncing.
        log.warning("Node %s read without its mesh node or its node-set data, skipping sync", device.node_id)
        return

    for processor_name in processor_sequence():
        proc_state = device.processors.get(processor_name)
        if not proc_state:
            continue

        if reopen_on_self_recovery(rollout, device, proc_state, node_data, event_log):
            continue

        if proc_state.status != ProcessorStatus.IN_PROGRESS:
            continue

        # An application bundle is its own kind: no node properties, no
        # float version, no reboot (see rollout_app).
        if is_app(processor_name):
            sync_app_processor(rollout, device, proc_state, node, event_log=event_log)
            continue

        # Reboot grace exit, on evidence rather than on connectivity: the device
        # is online AND has reported since we told it to apply the image. Online
        # alone is not enough — a rebooting node is held ONLINE, and
        # the poll that would refresh its data is the one being suppressed. The
        # version-match block below then decides COMPLETED vs. still in-progress
        # (e.g. the reboot did not apply the new image).
        if proc_state.is_rebooting:
            if not _reported_since(node, proc_state.commit_sent_at):
                continue
            proc_state.is_rebooting = False
            proc_state.reboot_grace_entered_at = None
            proc_state.last_progress_at = now()

        try:
            fw_props = get_firmware_properties(processor_name)
        except ValueError:
            log.debug("No firmware properties for %s, skipping sync", processor_name)
            continue

        current_version = node_data.get(fw_props.current)
        progress = node_data.get(fw_props.progress, 0)
        target_version_float = float(proc_state.target_version)

        # Reported OTA state (fw*sta); None until the node's first report.
        reported_state_raw = node_data.get(fw_props.state)
        reported_state = int(reported_state_raw) if reported_state_raw is not None else None

        # Ack detection: the device reports that it is working on (or has
        # finished working on) the request. Real activity at the ack (a
        # target in its bootloader, say) starts the progress clock, so the
        # bootloader-wedge watchdog below runs from the ack.
        if reported_state is not None and not proc_state.target_acked and reported_state >= FwOtaState.DOWNLOADING:
            proc_state.target_acked = True
            if has_real_firmware_activity(int(progress), current_version, target_version_float):
                proc_state.last_progress_at = now()
            log.info(
                "[%s] %s reported OTA state %s — device acknowledged firmware request",
                device.node_id,
                processor_name,
                reported_state,
            )
            if event_log:
                event_log.record(
                    job_id=rollout.rollout_id,
                    event_type="device_ack",
                    details={
                        "device_id": device.node_id,
                        "processor": processor_name,
                        "reason": "reported_ota_state",
                        "reported_state": reported_state,
                        "target_version": proc_state.target_version,
                    },
                )

        # Apply device-reported data directly (values are float32-canonicalized
        # on decode by MeshCodec).
        proc_state.current_version = str(current_version) if current_version is not None else None
        old_progress = proc_state.progress_percent
        proc_state.progress_percent = int(progress)
        # Record progress sample every sync cycle (not just on change)
        proc_state.progress_samples.append((now(), int(progress)))
        if int(progress) != old_progress and int(progress) > 0:
            proc_state.last_progress_at = now()

        # Bootloader-wedge watchdog (gateway-only mitigation).
        #
        # The coprocessor's bootloader has a hardcoded 5s RPC_IDLE_TIMEOUT_S, and the
        # main SoC has no per-RPC watchdogs, so any timing slip wedges the main SoC's
        # coprocessor DFU state machine silently before delivering the first
        # dfu_chunk. The result is the target's current version stuck at -101
        # (bootloader sentinel) and its progress stuck at 0 indefinitely, until the (much longer)
        # stall_timeout_sec fires.
        #
        # Detect the wedge in tens of seconds rather than tens of minutes
        # by flagging it as a retryable failure once the post-ack idle window
        # exceeds BOOTLOADER_WEDGE_TIMEOUT_SEC. The existing auto-retry path
        # picks it up and re-triggers, no extra retry logic needed.
        if (
            proc_state.target_acked
            and current_version is not None
            and current_version == BOOTLOADER_VERSION_SENTINEL
            and int(progress) == 0
            and proc_state.last_progress_at is not None
            and proc_state.status == ProcessorStatus.IN_PROGRESS
            # An armed/committing self-applied target at the sentinel is holding or rebooting by
            # design, not wedged — don't flag it.
            and proc_state.main_phase not in (MainPhase.ARMED, MainPhase.COMMITTING)
        ):
            elapsed_sec = (now() - proc_state.last_progress_at).total_seconds()
            if elapsed_sec >= BOOTLOADER_WEDGE_TIMEOUT_SEC:
                proc_state.status = ProcessorStatus.FAILED
                proc_state.error_code = FirmwareErrorCode.BOOTLOADER_WEDGE.value
                proc_state.error_message = (
                    f"{_label(processor_name)} stuck in bootloader for "
                    f"{elapsed_sec:.0f}s after DFU trigger ack "
                    f"(current_version={current_version})"
                )
                proc_state.failure_type = "retryable"
                proc_state.completed_at = now()
                log.warning(
                    "Bootloader wedge detected: %s on %s (elapsed=%.0fs, current_version=%s) — flagging retryable.",
                    processor_name,
                    device.node_id,
                    elapsed_sec,
                    current_version,
                )
                if event_log:
                    event_log.record(
                        job_id=rollout.rollout_id,
                        event_type="device_bootloader_wedge_detected",
                        details={
                            "device_id": device.node_id,
                            "processor": processor_name,
                            "current_version": current_version,
                            "elapsed_sec": elapsed_sec,
                            "last_progress_at": str(proc_state.last_progress_at),
                        },
                    )
                continue

        # The node's self-recovery: reverted fails the target for good, awaiting
        # its previous core holds it (no commit, no completion on the version).
        recovery = self_recovery_of(processor_name, reported_state, node_data.get(fw_props.error))
        if recovery is not None:
            apply_self_recovery(rollout, device, proc_state, recovery, current_version, event_log)
            continue
        clear_awaiting(proc_state)

        # Firmware-reported OTA failure: fail on the ERROR *transition* only.
        # A stale ERROR (seen again after a retry re-trigger) is ignored — the
        # firmware's own error holdoff moves the state back to DOWNLOADING when
        # it re-attempts, and a fresh failure re-enters ERROR from there.
        if reported_state is not None:
            entered_error = reported_state == FwOtaState.ERROR and proc_state.last_reported_state != int(
                FwOtaState.ERROR
            )
            proc_state.last_reported_state = reported_state
            if entered_error and proc_state.status == ProcessorStatus.IN_PROGRESS:
                raw_err = int(node_data.get(fw_props.error, 0) or 0)
                code, reason = map_fw_ota_error(raw_err)
                proc_state.status = ProcessorStatus.FAILED
                proc_state.error_code = code.value
                proc_state.error_message = f"{processor_name.upper()} reported OTA failure: {reason} (fw*err={raw_err})"
                proc_state.failure_type = "retryable"
                proc_state.completed_at = now()
                log.warning(
                    "[%s] %s reported OTA failure: %s (fw*err=%d) — flagging retryable",
                    device.node_id,
                    processor_name,
                    reason,
                    raw_err,
                )
                if event_log:
                    event_log.record(
                        job_id=rollout.rollout_id,
                        event_type="device_reported_ota_error",
                        details={
                            "device_id": device.node_id,
                            "processor": processor_name,
                            "fw_err": raw_err,
                            "reason": reason,
                            "error_code": code.value,
                        },
                    )
                continue

        # Main SoC download-then-commit sub-phase transitions. Only the
        # self-applied target holds an armed image; a fed one applies eagerly and
        # falls straight through to the
        # version-match COMPLETED block below. Gated on "not yet on target" so
        # an applied image always resolves to COMPLETED, never re-arms.
        if (
            reported_state is not None
            and IMAGE_TARGETS.applies_self(processor_name)
            and not version_matches(current_version, target_version_float)
        ):
            was_committing = proc_state.main_phase == MainPhase.COMMITTING
            new_phase = _main_phase_from_report(
                reported_state=reported_state,
                proc_state=proc_state,
                node_data=node_data,
                fw_props=fw_props,
                target_version=target_version_float,
            )
            if new_phase != proc_state.main_phase:
                # A phase transition is real device activity.
                proc_state.last_progress_at = now()
                proc_state.main_phase = new_phase
                if new_phase == MainPhase.ARMED and was_committing:
                    # The commit did not take. Clear the anchor so the next
                    # commit re-arms the wait from its own write, and say so
                    # once — this is the one case where a repeat commit is
                    # legitimate, and it should be legible as such.
                    proc_state.commit_sent_at = None
                    log.info(
                        "[%s] %s re-armed after missed commit — commit will be re-sent",
                        device.node_id,
                        processor_name,
                    )
                    if event_log:
                        event_log.record(
                            job_id=rollout.rollout_id,
                            event_type="device_commit_missed",
                            details={
                                "device_id": device.node_id,
                                "processor": processor_name,
                                "armed_version": proc_state.target_version,
                                "reported_state": reported_state,
                            },
                        )
                elif new_phase == MainPhase.ARMED:
                    log.info("[%s] %s armed — holding firmware, awaiting commit", device.node_id, processor_name)
                    if event_log:
                        event_log.record(
                            job_id=rollout.rollout_id,
                            event_type="device_armed",
                            details={
                                "device_id": device.node_id,
                                "processor": processor_name,
                                "armed_version": proc_state.target_version,
                            },
                        )

        if version_matches(current_version, target_version_float):
            proc_state.status = ProcessorStatus.COMPLETED
            proc_state.main_phase = None
            proc_state.completed_at = now()
            proc_state.progress_percent = 100
            proc_state.next_retry_at = None  # cleared: a completed processor has no pending retry
            proc_state.is_rebooting = False
            proc_state.reboot_grace_entered_at = None
            proc_state.commit_sent_at = None  # the commit landed; nothing is pending
            log.info("Processor %s completed for device %s", processor_name, device.node_id)
            if event_log:
                event_log.record(
                    job_id=rollout.rollout_id,
                    event_type="device_completed",
                    details={
                        "device_id": device.node_id,
                        "processor": processor_name,
                        "final_version": str(current_version),
                    },
                )

            # The goal property stays as written: a node whose current version
            # equals its goal does not download again.

    rollout.last_update_at = now()
