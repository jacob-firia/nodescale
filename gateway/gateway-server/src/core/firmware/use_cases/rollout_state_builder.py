# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""State building utilities for rollout coordination."""

import logging
from datetime import datetime
from typing import Any

from src.core.firmware.constants import FwOtaState
from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    MainPhase,
    ProcessorState,
    ProcessorStatus,
    RolloutState,
    RolloutStatus,
    StageState,
)
from src.core.firmware.rules import version_matches
from src.core.firmware.rules.image_targets import IMAGE_TARGETS, processor_sequence
from src.core.firmware.rules.self_recovery import SelfRecovery, self_recovery_of
from src.core.shared.clock import now
from src.infrastructure.persistence.models.firmware_models import FirmwareRollout
from src.mesh.features_desc import NODE_SET

log = logging.getLogger(__name__)


def rebuild_main_phase(
    current: float | None,
    progress: int,
    commit_value: float | None,
    target: float,
    reported_state: int | None = None,
    armed_value: float | None = None,
) -> tuple[ProcessorStatus, MainPhase | None]:
    """Reconstruct the self-applied target's (status, main_phase) from device-reported props.

    Pure and prop-driven so a gateway restart does not re-download a held image:
    a node already holding an armed image is rebuilt as ARMED (or COMMITTING)
    rather than PENDING (which would re-trigger the download). The next sync
    tick self-corrects any stale-data mis-phase.

    ``reported_state`` is the target's state property (FwOtaState), None until
    the node's first report. ``progress`` and ``commit_value`` (the target's
    progress and commit properties) do not decide the phase: without a state
    report the node rebuilds PENDING whatever its progress. ``armed_value`` is
    the target's armed property, the version of the image the node is holding —
    authoritative over an IDLE (or missing) state report, because the firmware
    refuses to re-download while it holds the target image, so rebuilding such a
    node as PENDING would strand it: the re-trigger writes a target the node
    already has and nothing would ever release the hold.
    """
    del progress, commit_value  # not evidence of a phase without a state report
    if version_matches(current, target):
        return ProcessorStatus.COMPLETED, None
    if reported_state is not None:
        state = int(reported_state)
        if state == FwOtaState.DOWNLOADING:
            return ProcessorStatus.IN_PROGRESS, MainPhase.DOWNLOADING
        if state == FwOtaState.ARMED:
            return ProcessorStatus.IN_PROGRESS, MainPhase.ARMED
        if state == FwOtaState.COMMITTING:
            return ProcessorStatus.IN_PROGRESS, MainPhase.COMMITTING
    if armed_value is not None and version_matches(armed_value, target):
        return ProcessorStatus.IN_PROGRESS, MainPhase.ARMED
    # IDLE, ERROR and no report yet rebuild as PENDING so the orchestrator
    # (re-)triggers; a fresh ERROR after the re-trigger fails the attempt in state sync.
    return ProcessorStatus.PENDING, None


def rebuild_fed_status(
    current: float | None,
    target: float,
    reported_state: int | None = None,
) -> ProcessorStatus:
    """Reconstruct a fed target's status from device-reported props.

    Deliberately narrower than :func:`rebuild_main_phase`, and deliberately not
    reusing it. A fed chip has no arm/commit sub-phase — ``MainPhase`` belongs to
    the self-applied target, and every ARMED release path is gated on it — so a
    fed target rebuilt into a phase could never leave it.

    A node that has not reported its state yet rebuilds PENDING and is
    re-triggered, which is safe because the update gate requires a version
    difference and so ignores a redundant target.
    """
    if version_matches(current, target):
        return ProcessorStatus.COMPLETED
    if reported_state is None:
        return ProcessorStatus.PENDING
    state = int(reported_state)
    if state == FwOtaState.DOWNLOADING:
        return ProcessorStatus.IN_PROGRESS
    if state == FwOtaState.COMMITTING:
        # Flashed, rebooting. The firmware self-heals this back to IDLE and
        # holds off re-attempts for a grace period of its own, so the gateway waits
        # it out rather than re-deciding a phase the device has already left.
        return ProcessorStatus.IN_PROGRESS
    # IDLE and ERROR rebuild as PENDING so the orchestrator (re-)triggers.
    return ProcessorStatus.PENDING


def rebuild_processor_state(
    processor_name: str,
    node_data: dict[str, Any],
    target: float,
) -> tuple[ProcessorStatus, MainPhase | None]:
    """Reconstruct one processor's (status, main_phase) from what the device reports.

    Dispatches on how the target applies, because the two are not the same shape:
    the self-applied target has a download → armed → committing sub-phase the
    gateway must not restart, a fed one applies eagerly and has only a status. Returns PENDING for a processor whose
    property names cannot be resolved.
    """
    from src.core.firmware.rules.firmware_properties import get_firmware_properties

    try:
        fw_props = get_firmware_properties(processor_name)
    except (ValueError, KeyError):
        return ProcessorStatus.PENDING, None

    raw_state = node_data.get(fw_props.state)
    reported_state = int(raw_state) if raw_state is not None else None

    if IMAGE_TARGETS.applies_self(processor_name):
        # A node in self-recovery is neither done nor to be re-triggered: the
        # next sync fails a reverted one with its reason and holds an awaiting one.
        recovery = self_recovery_of(processor_name, reported_state, node_data.get(fw_props.error))
        if recovery is SelfRecovery.REVERTED:
            return ProcessorStatus.IN_PROGRESS, None
        if recovery is SelfRecovery.AWAITING_PREVIOUS:
            return ProcessorStatus.IN_PROGRESS, None
        return rebuild_main_phase(
            node_data.get(fw_props.current),
            int(node_data.get(fw_props.progress, 0) or 0),
            node_data.get(fw_props.commit, 0.0) if fw_props.commit else 0.0,
            target,
            reported_state=reported_state,
            armed_value=node_data.get(fw_props.armed) if fw_props.armed else None,
        )

    return rebuild_fed_status(node_data.get(fw_props.current), target, reported_state), None


def rebuild_rollout_state(
    db_rollout: FirmwareRollout,
    node_adapter: Any,
    node_registry: Any,
) -> RolloutState:
    """Rebuild rollout state from database record and device properties.

    Args:
        db_rollout: Database rollout record
        node_adapter: FirmwareNodeAdapter for snapshot lookups
        node_registry: NodeRegistry for canonical aggregate reads

    Returns:
        Rebuilt RolloutState with device assignments and processor states
    """
    # Create stage states
    stages = [
        StageState(
            stage_number=i,
            target_percentage=percentage,
        )
        for i, percentage in enumerate(db_rollout.stage_percentages)
    ]

    # Create device states with processor states
    devices = {}
    for node_id in db_rollout.node_ids:
        device_state = create_device_state(
            node_id=node_id,
            firmware_targets=db_rollout.firmware_targets,
            stage_number=0,  # Will be assigned below
            node_adapter=node_adapter,
            node_registry=node_registry,
            max_retries=db_rollout.max_retries,
            reconstruct_phase=True,
        )
        devices[node_id] = device_state

    # Assign devices to stages (deterministic distribution)
    assign_devices_to_stages(
        devices=devices,
        stages=stages,
        stage_percentages=db_rollout.stage_percentages,
    )

    # Strip empty stages (e.g. 1 device with [5, 25, 100] → single stage)
    stages, effective_percentages = strip_empty_stages_from_rollout(
        stages,
        devices,
        db_rollout.stage_percentages,
    )

    # Create rollout state
    rollout_state = RolloutState(
        rollout_id=db_rollout.rollout_id,
        node_ids=db_rollout.node_ids,
        firmware_targets=db_rollout.firmware_targets,
        stage_percentages=effective_percentages,
        auto_advance_stages=db_rollout.auto_advance_stages,
        auto_pause_threshold=db_rollout.auto_pause_threshold,
        scheduled_for=db_rollout.scheduled_for,
        trigger_timeout_sec=db_rollout.trigger_timeout_sec,
        stall_timeout_sec=db_rollout.stall_timeout_sec,
        max_retries=db_rollout.max_retries,
        max_concurrent=db_rollout.max_concurrent,
        soak_time_minutes=db_rollout.soak_time_minutes,
        min_success_rate=db_rollout.min_success_rate,
        arm_timeout_sec=db_rollout.arm_timeout_sec,
        status=RolloutStatus(db_rollout.status),
        devices=devices,
        stages=stages,
        created_at=db_rollout.created_at,
        last_update_at=now(),
        created_by=db_rollout.created_by or "unknown",
    )

    # Restore the stage clock before resolving the resume point: a hold's
    # duration is measured from the current stage's completion time, and the
    # orchestrator only re-stamps a stage that has none.
    apply_stage_timestamps(stages, getattr(db_rollout, "stage_timestamps", None))

    # Resume at the first stage with non-terminal devices, but never past the
    # stage the rollout was actually authorized to run. A missing or unset
    # value reads as "only stage 0 was ever approved": the column's default is
    # applied by the database at INSERT, so a row that has not been flushed
    # yet — and any row written before the column existed — arrives as None.
    approved_stage = getattr(db_rollout, "approved_stage", None)
    rollout_state.current_stage = resolve_resume_stage(
        progress_stage=find_current_stage(rollout_state),
        approved_stage=approved_stage if approved_stage is not None else 0,
        total_stages=len(stages),
    )

    return rollout_state


def find_current_stage(rollout: RolloutState) -> int:
    """Find the first stage with devices that are not in terminal state.

    Args:
        rollout: Rollout state

    Returns:
        Stage number (0-indexed), or last stage if all complete
    """
    for stage in rollout.stages:
        if not stage.is_complete(rollout.devices):
            return stage.stage_number

    # All stages complete
    return len(rollout.stages) - 1


def _reconstruct_self_phase(
    processor_name: str,
    node_data: dict[str, Any],
    target: float,
) -> tuple[ProcessorStatus, MainPhase | None]:
    """Read the self-applied target's (status, main_phase) a device's own properties imply.

    Wraps rebuild_main_phase with the property lookups; returns a plain PENDING
    when the processor's property names cannot be resolved.
    """
    from src.core.firmware.rules.firmware_properties import get_firmware_properties

    try:
        fw_props = get_firmware_properties(processor_name)
    except (ValueError, KeyError):
        return ProcessorStatus.PENDING, None

    reported_state_raw = node_data.get(fw_props.state)
    return rebuild_main_phase(
        node_data.get(fw_props.current),
        int(node_data.get(fw_props.progress, 0) or 0),
        node_data.get(fw_props.commit, 0.0) if fw_props.commit else 0.0,
        target,
        reported_state=int(reported_state_raw) if reported_state_raw is not None else None,
        armed_value=node_data.get(fw_props.armed) if fw_props.armed else None,
    )


#: Stage clock fields carried across a restart. ``device_ids`` is re-derived
#: from the stage assignment and ``commit_device_depths`` is a per-run cache,
#: so neither is persisted.
STAGE_TIMESTAMP_FIELDS = ("started_at", "approved_at", "completed_at", "soak_until")


def serialize_stage_timestamps(stages: list[StageState]) -> list[dict[str, str | None]]:
    """Render each stage's clock as ISO strings, in stripped-stage order.

    Positional, not keyed by stage number, because that is how the rebuild
    reads it back — stage numbers are reassigned during empty-stage stripping.
    """
    return [
        {field: (value.isoformat() if (value := getattr(stage, field)) else None) for field in STAGE_TIMESTAMP_FIELDS}
        for stage in stages
    ]


def apply_stage_timestamps(stages: list[StageState], stored: Any) -> None:
    """Restore persisted stage clocks onto freshly rebuilt stages.

    Applied positionally and defensively: a rollout that lost a node can
    rebuild with fewer stages than were recorded, so extra entries are dropped
    and missing ones simply leave the stage's timestamps unset. An unparseable
    value is skipped rather than raised — a corrupt clock should cost the hold
    duration, not the whole rollout's ability to resume.
    """
    if not isinstance(stored, list):
        return

    for stage, entry in zip(stages, stored, strict=False):
        if not isinstance(entry, dict):
            continue
        for field in STAGE_TIMESTAMP_FIELDS:
            raw = entry.get(field)
            if not raw:
                continue
            try:
                setattr(stage, field, datetime.fromisoformat(str(raw).replace("Z", "+00:00")))
            except ValueError:
                log.warning("Ignoring unparseable %s %r on stage %d", field, raw, stage.stage_number)


def resolve_resume_stage(*, progress_stage: int, approved_stage: int, total_stages: int) -> int:
    """Pick the stage a rebuilt rollout resumes at, respecting its approval gate.

    ``progress_stage`` is where device state says the work has got to, and on
    its own it is the wrong answer for a rollout parked at a manual gate: once
    the canary is terminal, the first stage with non-terminal devices is the
    one the gate exists to hold back, so resuming there walks straight through
    it. ``approved_stage`` is the durable record of what a human (or an
    auto-advance decision) actually released, so it caps the resume point.

    Taking the minimum rather than the approved stage outright keeps the
    other direction working: if a device in an earlier
    stage has gone non-terminal again (rolled back, or replaced since the
    approval), that stage still needs attention and the rollout drops back to
    it.

    Args:
        progress_stage: Stage derived from device state (``find_current_stage``).
        approved_stage: Highest stage authorized, from the rollout record.
        total_stages: Stage count after empty-stage stripping.

    Returns:
        Zero-indexed stage to resume at, clamped into range. The clamp matters
        because stripping is recomputed on rebuild: a rollout that lost a
        node can come back with fewer stages than when it was approved.
    """
    last_stage = max(total_stages - 1, 0)
    capped = min(progress_stage, approved_stage)
    return max(0, min(capped, last_stage))


def create_device_state(  # noqa: C901
    node_id: str,
    firmware_targets: dict[str, str],
    stage_number: int,
    node_adapter: Any,
    node_registry: Any,
    max_retries: int = 3,
    *,
    reconstruct_phase: bool = False,
) -> DeviceRolloutState:
    """Create device rollout state with processor states.

    Args:
        node_id: Node ID
        firmware_targets: Dict of processor -> target version
        stage_number: Stage this device is assigned to
        node_adapter: FirmwareNodeAdapter for snapshot lookups
        node_registry: NodeRegistry for canonical aggregate reads
        max_retries: Snapshot of the parent rollout's max_retries policy
            (default 3 matches RolloutState's default for stand-alone use).
        reconstruct_phase: On gateway-restart rebuild, derive the self-applied
            target's status/main_phase from device props (so a held/armed image is not
            re-downloaded). Initial creation leaves it False (fresh PENDING).

    Returns:
        DeviceRolloutState with processor states initialized
    """
    # Read current firmware versions from device for from_version snapshot.
    # Values are float32-canonicalized on decode by MeshCodec,
    # so node_data already contains clean shortest-round-trip floats (e.g. firmware's
    # 1.2999999... echo of 1.3 arrives as 1.3, and 0.71 is preserved as 0.71).
    # Lazy import to avoid circular dependency (state_builder -> firmware_properties -> domain.mesh -> devices)
    from src.core.firmware.rules.firmware_properties import get_firmware_properties
    from src.core.firmware.use_cases.rollout_app import is_app, read_app_data, rebuild_app_status

    from_versions: dict[str, str | None] = {}
    snapshot = node_adapter.get_node_by_id(node_id)
    node_data: dict[str, Any] | None = None
    aggregate = None
    if snapshot is not None:
        aggregate = node_registry.get(snapshot.device_id)
        if aggregate is not None:
            node_data = aggregate.get_feature_data(NODE_SET)
    app_data = read_app_data(aggregate)

    sequence = processor_sequence()
    for processor_name in sequence:
        if is_app(processor_name):
            cur = (app_data or {}).get("cur")
            from_versions[processor_name] = cur if isinstance(cur, str) and cur else None
        elif processor_name in firmware_targets and node_data is not None:
            try:
                fw_props = get_firmware_properties(processor_name)
                raw = node_data.get(fw_props.current)
                from_versions[processor_name] = str(raw) if raw is not None else None
            except ValueError:
                from_versions[processor_name] = None
        else:
            from_versions[processor_name] = None

    # Create processor states
    processors = {}

    for processor_name in sequence:
        if processor_name not in firmware_targets:
            # An untargeted application is left out rather than SKIPPED: the
            # app processor exists only on rollouts that name one, so an
            # image rollout reads exactly as it did before bundles existed.
            if is_app(processor_name):
                continue
            processors[processor_name] = ProcessorState(
                processor=processor_name,
                target_version="",
                status=ProcessorStatus.SKIPPED,
            )
            continue

        status = ProcessorStatus.PENDING
        main_phase: MainPhase | None = None
        started_at = None
        last_progress_at = None
        commit_sent_at = None

        if reconstruct_phase and is_app(processor_name) and app_data is not None:
            status = rebuild_app_status(app_data, firmware_targets[processor_name])
            if status == ProcessorStatus.IN_PROGRESS:
                started_at = now()
                last_progress_at = now()
        elif reconstruct_phase and IMAGE_TARGETS.applies_self(processor_name) and node_data is not None:
            status, main_phase = _reconstruct_self_phase(
                processor_name, node_data, float(firmware_targets[processor_name])
            )
            if status == ProcessorStatus.IN_PROGRESS:
                # Give reconstructed in-progress states a timeout reference.
                started_at = now()
                last_progress_at = now()
            if main_phase == MainPhase.COMMITTING:
                # Mid-reboot, but the restart lost when the commit was written.
                # Anchor the rejoin wait here so it gets a full window rather
                # than expiring the moment the rollout is resumed.
                commit_sent_at = now()

        processors[processor_name] = ProcessorState(
            processor=processor_name,
            target_version=firmware_targets[processor_name],
            status=status,
            main_phase=main_phase,
            started_at=started_at,
            last_progress_at=last_progress_at,
            commit_sent_at=commit_sent_at,
            from_version=from_versions.get(processor_name),
        )

    return DeviceRolloutState(
        node_id=node_id,
        stage_number=stage_number,
        processors=processors,
        max_retries=max_retries,
    )


def assign_devices_to_stages(
    devices: dict[str, DeviceRolloutState],
    stages: list[StageState],
    stage_percentages: list[int],
) -> None:
    """Assign devices to stages based on percentages (deterministic).

    Args:
        devices: Dict of node_id -> DeviceRolloutState
        stages: List of StageState objects
        stage_percentages: List of cumulative percentages
    """
    from src.core.firmware.rules.firmware_rules import compute_stage_device_counts

    device_list = list(devices.values())
    total_devices = len(device_list)
    counts = compute_stage_device_counts(total_devices, stage_percentages)

    device_index = 0
    for i, count in enumerate(counts):
        for _ in range(count):
            if device_index >= total_devices:
                break
            device = device_list[device_index]
            device.stage_number = i
            stages[i].device_ids.add(device.node_id)
            device_index += 1


def strip_empty_stages_from_rollout(
    stages: list[StageState],
    devices: dict[str, DeviceRolloutState],
    stage_percentages: list[int],
) -> tuple[list[StageState], list[int]]:
    """Remove empty stages and renumber remaining stages and devices.

    Args:
        stages: List of StageState objects (may contain empty stages)
        devices: Dict of node_id -> DeviceRolloutState
        stage_percentages: Cumulative percentages

    Returns:
        Tuple of (filtered stages, filtered percentages)
    """
    from src.core.firmware.rules.firmware_rules import (
        compute_stage_device_counts,
        strip_empty_stages,
    )

    counts = compute_stage_device_counts(len(devices), stage_percentages)
    new_pcts, _new_counts = strip_empty_stages(stage_percentages, counts)

    # If nothing was stripped, return as-is
    if len(new_pcts) == len(stage_percentages):
        return stages, stage_percentages

    # Build new stages from non-empty ones
    new_stages: list[StageState] = []
    new_stage_num = 0
    for stage in stages:
        if len(stage.device_ids) > 0:
            stage.stage_number = new_stage_num
            stage.target_percentage = new_pcts[new_stage_num]
            new_stages.append(stage)
            new_stage_num += 1

    # Update device stage numbers
    for device in devices.values():
        for new_idx, stage in enumerate(new_stages):
            if device.node_id in stage.device_ids:
                device.stage_number = new_idx
                break

    return new_stages, new_pcts
