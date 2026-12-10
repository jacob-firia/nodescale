# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""In-memory state models for firmware rollout orchestration.

These models track ephemeral state during multi-processor rollouts and can be
rebuilt from device firmware properties on gateway restart. This minimizes
flash writes (max 2 DB writes per rollout: create + finalize).
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from src.core.firmware.constants import (
    DEFAULT_ROLLOUT_ARM_TIMEOUT_SEC,
    DEFAULT_ROLLOUT_MAX_CONCURRENT,
    DEFAULT_ROLLOUT_STALL_TIMEOUT_SEC,
)
from src.core.shared.ring_buffer import RingBuffer


class ProcessorStatus(Enum):
    """Status of a processor update within a device rollout."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"


class RolloutStatus(Enum):
    """Overall status of a firmware rollout."""

    PENDING = "pending"  # Scheduled for future start
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


# A rollout in one of these is open: the coordinator drives it, it holds its
# nodes, and a restart loads it again.
OPEN_ROLLOUT_STATUSES = (RolloutStatus.PENDING, RolloutStatus.ACTIVE, RolloutStatus.PAUSED)

# A rollout in one of these has finished: its row is final and kept as the
# record of what ran.
FINISHED_ROLLOUT_STATUSES = (RolloutStatus.COMPLETED, RolloutStatus.FAILED, RolloutStatus.CANCELLED)


class MainPhase(Enum):
    """The self-applied target's download-then-commit sub-phase, orthogonal to ProcessorStatus.

    Only meaningful for the self-applied image target (the chip the node's core
    runs on) while status==IN_PROGRESS; a fed target leaves main_phase=None (it
    applies eagerly and goes straight to COMPLETED).
    DOWNLOADING -> ARMED (image downloaded+verified+held, no reboot) ->
    COMMITTING (commit signal written, node rebooting to apply).
    """

    DOWNLOADING = "downloading"
    ARMED = "armed"
    COMMITTING = "committing"


@dataclass
class ProcessorState:
    """Track state for a single processor update on one device.

    This represents ephemeral operational state that can be rebuilt from
    device firmware properties on gateway restart.
    """

    processor: str  # an image target's id, or "app"
    target_version: str
    status: ProcessorStatus
    batch_id: str | None = None
    current_version: str | None = None
    from_version: str | None = None  # Snapshot at rollout creation (stable display value)
    progress_percent: int = 0
    error_code: str | None = None  # FirmwareErrorCode value
    error_message: str | None = None  # Human-readable detail
    started_at: datetime | None = None
    completed_at: datetime | None = None
    last_progress_at: datetime | None = None
    retry_count: int = 0
    failure_type: str | None = None  # "retryable" | "non_retryable"
    target_acked: bool = False  # Device cleared target property (receipt ack)

    # Reboot resilience / retry transparency (ephemeral display + timeout-control
    # metadata; rebuilt from device polling on restart). is_rebooting is a FLAG —
    # status stays IN_PROGRESS while the device reboots/rejoins the mesh.
    is_rebooting: bool = False
    reboot_grace_entered_at: datetime | None = None
    next_retry_at: datetime | None = None

    # When the self-applied target's commit signal was written. Anchors two things: the
    # data-freshness test in state sync (a report the device sent *before* the
    # commit says nothing about whether it took), and the awaiting-rejoin
    # patience window, which must outlast a slow Wi-SUN rejoin on a large mesh.
    # None for a fed target and for one that has not been committed yet.
    commit_sent_at: datetime | None = None

    # When the trigger path first declined to act because the gateway could not
    # read the device. Set while a PENDING processor waits for the fleet to
    # speak, cleared the moment it does. Anchors the hold deadline: waiting is
    # correct for a device the gateway has merely not polled yet, but it must
    # not be indefinite for one that is never coming back.
    awaiting_read_since: datetime | None = None

    # The self-applied target's download-then-commit sub-phase (None for a fed target and pre-trigger).
    # Orthogonal to status, which stays IN_PROGRESS across the whole
    # download->armed->committing span (same pattern as is_rebooting).
    main_phase: "MainPhase | None" = None

    # Last fw*sta value seen from the device (FwOtaState wire value), or None
    # if the device has not reported one yet. Used to
    # fail on ERROR *transitions* only: a stale ERROR report must not re-fail
    # a retried attempt before the firmware's own error holdoff lets it
    # re-attempt (which moves the state back to DOWNLOADING first).
    last_reported_state: int | None = None

    # app only: when the gateway wrote app.set = "" to clear a goal the node
    # had failed, before writing it again (the node does not retry a failed
    # goal until app.set changes). None when no clear is outstanding.
    app_goal_cleared_at: datetime | None = None

    progress_samples: RingBuffer[Any] = field(default_factory=lambda: RingBuffer[Any](30))


@dataclass
class DeviceRolloutState:
    """Track rollout state for a single device (node) across all processors."""

    node_id: str
    stage_number: int  # 0-indexed stage this device is assigned to
    processors: dict[str, ProcessorState]  # processor name -> state

    # Set once the device's reported firmware has been folded into the rebuilt
    # processor states. False on a freshly-rebuilt device, because a restart has
    # no fleet data to fold in yet — see reconcile_from_report.
    report_reconciled: bool = False
    # Snapshot of the parent rollout's max_retries; used by overall_status
    # to decide whether a FAILED/TIMED_OUT processor with retries left is
    # still a non-terminal "awaiting retry" state. Default matches
    # RolloutState.max_retries default so hand-built test fixtures stay
    # green without modification.
    max_retries: int = 3

    @property
    def current_processor(self) -> ProcessorState | None:
        """Get the processor currently being updated (status=IN_PROGRESS)."""
        for proc_state in self.processors.values():
            if proc_state.status == ProcessorStatus.IN_PROGRESS:
                return proc_state
        return None

    @property
    def overall_status(self) -> ProcessorStatus:
        """Compute overall device status from processor statuses.

        Priority: failed (terminal) > in_progress > completed > pending.

        A FAILED/TIMED_OUT processor with failure_type='retryable' AND
        retry_count < max_retries is NOT terminal — it is awaiting retry,
        which the orchestrator will run on a subsequent tick. Treat it as
        IN_PROGRESS so the rollup (and downstream `_is_rollout_complete`)
        does not finalize the rollout before retries can run.
        """
        statuses = [p.status for p in self.processors.values()]

        has_terminal_failure = any(
            p.status in (ProcessorStatus.FAILED, ProcessorStatus.TIMED_OUT)
            and not (p.failure_type == "retryable" and p.retry_count < self.max_retries)
            for p in self.processors.values()
        )
        has_pending_retry = any(
            p.status in (ProcessorStatus.FAILED, ProcessorStatus.TIMED_OUT)
            and p.failure_type == "retryable"
            and p.retry_count < self.max_retries
            for p in self.processors.values()
        )

        if has_terminal_failure:
            return ProcessorStatus.FAILED
        if has_pending_retry or ProcessorStatus.IN_PROGRESS in statuses:
            return ProcessorStatus.IN_PROGRESS
        # Device is complete if all processors are either COMPLETED or SKIPPED
        if all(s in (ProcessorStatus.COMPLETED, ProcessorStatus.SKIPPED) for s in statuses):
            return ProcessorStatus.COMPLETED
        # Device is cancelled if any processor is cancelled and none are failed/in-progress
        if ProcessorStatus.CANCELLED in statuses:
            return ProcessorStatus.CANCELLED
        return ProcessorStatus.PENDING

    @property
    def overall_progress(self) -> int:
        """Calculate weighted average progress across TARGETED processors (0-100).

        Excludes SKIPPED and CANCELLED processors so that single-targeted-processor
        rollouts can reach 100% on completion. Without this filter, a rollout
        targeting only a fed chip on a device with 2 known processors caps at 50%
        because the SKIPPED main SoC stays at progress_percent=0 forever
        and gets averaged in.
        """
        targeted = [
            p for p in self.processors.values() if p.status not in (ProcessorStatus.SKIPPED, ProcessorStatus.CANCELLED)
        ]
        if not targeted:
            return 0

        total_progress = sum(p.progress_percent for p in targeted)
        return total_progress // len(targeted)


@dataclass
class StageState:
    """Track state for one rollout stage."""

    stage_number: int
    target_percentage: int  # Percentage of devices in this stage
    device_ids: set[str] = field(default_factory=set)
    started_at: datetime | None = None
    approved_at: datetime | None = None
    completed_at: datetime | None = None
    soak_until: datetime | None = None
    # {node_id: mesh depth} cached once when the commit phase opens, used to
    # release commits deepest-first. None until computed; {} if topology was
    # unavailable (commit then degrades to a single flat wave).
    commit_device_depths: dict[str, int] | None = None

    def is_complete(self, devices: dict[str, DeviceRolloutState]) -> bool:
        """Check if all devices in this stage are done (completed or failed)."""
        for device_id in self.device_ids:
            device = devices.get(device_id)
            if device is None:
                continue

            status = device.overall_status
            if status not in (
                ProcessorStatus.COMPLETED,
                ProcessorStatus.FAILED,
                ProcessorStatus.TIMED_OUT,
                ProcessorStatus.CANCELLED,
            ):
                return False

        return True


@dataclass
class RolloutState:
    """Track complete state for a multi-processor firmware rollout.

    This is the root state object that contains all device and stage states.
    Can be rebuilt from database rollout record + device firmware properties.
    """

    rollout_id: str
    node_ids: list[str]
    firmware_targets: dict[str, str]  # processor -> target version
    stage_percentages: list[int]  # e.g., [10, 50, 100]
    auto_advance_stages: bool
    auto_pause_threshold: int | None  # Failure rate percentage
    scheduled_for: datetime | None  # null = immediate start
    status: RolloutStatus
    devices: dict[str, DeviceRolloutState]
    stages: list[StageState]
    created_at: datetime
    last_update_at: datetime
    finalized_at: datetime | None = None  # Set when rollout reaches terminal state
    current_stage: int = 0
    trigger_timeout_sec: int = 30  # Timeout for first progress after trigger
    stall_timeout_sec: int = DEFAULT_ROLLOUT_STALL_TIMEOUT_SEC
    max_retries: int = 3
    max_concurrent: int = DEFAULT_ROLLOUT_MAX_CONCURRENT
    soak_time_minutes: int = 0  # 0 = no soak
    min_success_rate: int | None = None  # percentage (e.g., 95)
    # Max seconds to wait for all armable nodes in a stage to reach ARMED
    # before releasing the commit with whatever is armed. Releases stragglers.
    arm_timeout_sec: int = DEFAULT_ROLLOUT_ARM_TIMEOUT_SEC
    # Operator who started the rollout. Persisted on the DB record; mirrored
    # here so the status response can name them without a second query (the
    # holding-for-approval banner attributes the pending decision).
    created_by: str = "unknown"

    @property
    def total_devices(self) -> int:
        """Total number of devices in rollout."""
        return len(self.devices)

    @property
    def devices_completed(self) -> int:
        """Count devices with all processors completed."""
        return sum(1 for device in self.devices.values() if device.overall_status == ProcessorStatus.COMPLETED)

    @property
    def devices_failed(self) -> int:
        """Count devices with any processor failed."""
        return sum(1 for device in self.devices.values() if device.overall_status == ProcessorStatus.FAILED)

    @property
    def devices_in_progress(self) -> int:
        """Count devices currently being updated."""
        return sum(1 for device in self.devices.values() if device.overall_status == ProcessorStatus.IN_PROGRESS)

    @property
    def devices_awaiting_rejoin(self) -> int:
        """Count devices that have applied an image and not yet been heard from.

        A subset of ``devices_in_progress``: the processor stays IN_PROGRESS
        while ``is_rebooting``. On a large mesh the rejoin is the longest step
        of the whole rollout, so an operator watching hundreds of nodes needs
        this separated from "still downloading" rather than folded into one
        in-progress bucket.
        """
        return sum(
            1 for device in self.devices.values() if any(proc.is_rebooting for proc in device.processors.values())
        )

    @property
    def failure_rate(self) -> float:
        """Calculate failure rate as a fraction (0.0-1.0)."""
        if self.total_devices == 0:
            return 0.0
        return self.devices_failed / self.total_devices

    @property
    def overall_progress(self) -> int:
        """Calculate average progress across all devices (0-100)."""
        if not self.devices:
            return 0

        total_progress = sum(device.overall_progress for device in self.devices.values())
        return total_progress // len(self.devices)

    @property
    def current_stage_state(self) -> StageState | None:
        """The StageState for ``current_stage``, or None if there are no stages."""
        if not self.stages:
            return None
        if 0 <= self.current_stage < len(self.stages):
            return self.stages[self.current_stage]
        return None

    @property
    def awaiting_approval(self) -> bool:
        """Whether the rollout is stopped at a stage gate waiting on a human.

        Thin wrapper over the pure rule so every caller — the status response,
        the list summary, and the diagnostic handler — reads one derivation.
        """
        from src.core.firmware.rules.firmware_rules import derive_awaiting_approval

        stage = self.current_stage_state
        if stage is None:
            return False
        return derive_awaiting_approval(
            rollout_status=self.status.value,
            current_stage=self.current_stage,
            total_stages=len(self.stages),
            current_stage_complete=stage.is_complete(self.devices),
        )

    @property
    def holding_since(self) -> datetime | None:
        """When the current approval hold began; None when not holding."""
        from src.core.firmware.rules.firmware_rules import derive_holding_since

        stage = self.current_stage_state
        if stage is None:
            return None
        return derive_holding_since(
            awaiting_approval=self.awaiting_approval,
            stage_completed_at=stage.completed_at,
            device_completion_times=[
                proc.completed_at
                for device_id in stage.device_ids
                if (device := self.devices.get(device_id)) is not None
                for proc in device.processors.values()
            ],
        )

    def should_auto_pause(self) -> bool:
        """Check if rollout should auto-pause due to failure rate."""
        if self.auto_pause_threshold is None:
            return False

        # Convert threshold percentage to fraction
        threshold_fraction = self.auto_pause_threshold / 100.0
        return self.failure_rate > threshold_fraction
