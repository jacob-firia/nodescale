# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What a rollout answers with, worked out apart from the coordinator that runs it.

``RolloutCoordinator`` owns the live rollouts and every command on them. This
module holds what it computes without holding any of its state: the checks on
a new rollout's targets, the status, list and rollback answers built from a
live rollout, a history entry or a retained row, and the reads and writes of a
rollout's row in the session it is given.
"""

import logging
from collections import Counter
from typing import Any

from src.core.devices.node_queries import get_config
from src.core.firmware.constants import DEFAULT_ROLLOUT_ARM_TIMEOUT_SEC
from src.core.firmware.firmware_state import (
    FINISHED_ROLLOUT_STATUSES,
    ProcessorStatus,
    RolloutState,
    RolloutStatus,
)
from src.core.firmware.rules.image_targets import processor_sequence
from src.infrastructure.persistence.models.firmware_models import FirmwareRollout
from src.mesh.features_desc import NODE_SET

log = logging.getLogger(__name__)

# The finished statuses as a row stores them.
_FINISHED_VALUES = [status.value for status in FINISHED_ROLLOUT_STATUSES]


def _resolve_device_name(store: Any, node_id: str) -> str:
    """Resolve a device's display name from NodeConfig.

    Returns ``cfg.name`` when set, otherwise falls back to ``node_id``.
    Mirrors the convention the device lists use.
    """
    if store is None:
        return node_id
    cfg = get_config(store, node_id)
    if cfg is None:
        return node_id
    return cfg.name or cfg.node_id


def _build_device_dict(device: Any, store: Any) -> dict[str, Any]:
    """Build the per-device dict returned by ``get_rollout_status``."""
    return {
        "node_id": device.node_id,
        "name": _resolve_device_name(store, device.node_id),
        "stage_number": device.stage_number,
        "overall_status": device.overall_status.value,
        "overall_progress": device.overall_progress,
        "processors": {
            proc_name: {
                "status": proc.status.value,
                "target_version": proc.target_version,
                "current_version": proc.current_version,
                "from_version": proc.from_version,
                "progress_percent": proc.progress_percent,
                "error_code": proc.error_code,
                "error_message": proc.error_message,
                "is_rebooting": proc.is_rebooting,
                "next_retry_at": proc.next_retry_at,
                "target_acked": proc.target_acked,
                "retry_count": proc.retry_count,
                "main_phase": proc.main_phase.value if proc.main_phase else None,
                "commit_sent_at": proc.commit_sent_at,
            }
            for proc_name, proc in device.processors.items()
        },
    }


def final_device_results(rollout: Any, store: Any) -> list[dict[str, Any]]:
    """What a finishing rollout did to each device, to keep once it is gone.

    The per-device dicts ``get_rollout_status`` answers with, made safe to
    store as JSON: a finished processor waits on no retry and no reboot, so
    those stamps are dropped rather than serialized. Kept on the rollout's
    row, so ``/devices`` still answers which device failed, and why, once the
    rollout has finished and after a restart.
    """
    results = []
    for device in rollout.devices.values():
        entry = _build_device_dict(device, store)
        for proc in entry["processors"].values():
            proc["next_retry_at"] = None
            proc["commit_sent_at"] = None
            proc["is_rebooting"] = False
        results.append(entry)
    return results


def normalize_firmware_targets(firmware_targets: dict[str, str]) -> dict[str, str]:
    """Canonicalize processor keys, rejecting any the rollout cannot act on.

    Every downstream reader matches processor keys exactly against the lowercase
    ``processor_sequence()`` — ``create_device_state`` decides SKIPPED that way,
    and so does the firmware-in-use guard that stops an image being deleted out
    from under a live rollout. A key that misses produces a device whose every
    processor is SKIPPED, whose ``overall_status`` is therefore COMPLETED, and a
    rollout that finalizes "completed, N devices" on its first tick having
    written nothing to anything. Since finalized rollouts became durable, that
    fabricated success also outlives the process.

    So: fold case, because a caller writing a processor name in capitals plainly means the lower-case one, and the
    name is spelled that way in most human-facing text — but refuse a name that
    is not a processor at all, rather than silently skipping it.

    Raises:
        ValueError: on an unknown processor name, or on two keys that differ
            only by case (which target is meant is genuinely ambiguous).
    """
    normalized: dict[str, str] = {}
    sequence = processor_sequence()
    for raw_name, version in firmware_targets.items():
        name = raw_name.lower()
        if name not in sequence:
            known = ", ".join(sequence)
            raise ValueError(f"Unknown firmware processor {raw_name!r} (expected one of: {known})")
        if name in normalized:
            raise ValueError(f"Firmware target {name!r} given more than once")
        normalized[name] = version
    return normalized


def check_app_target(
    node_ids: list[str],
    target: str,
    *,
    firmware_provider: Any,
    node_adapter: Any,
    node_registry: Any,
) -> str | None:
    """Why an ``app`` target cannot be rolled out, or None if it can.

    Three refusals, each a 400 at the door rather than a fleet of failures:

    * the target is not ``<app>@<version>``;
    * the firmware library does not hold that bundle (every node would report
      NOT_FOUND);
    * none of the targeted devices runs the ``app`` feature set — every device
      the gateway has read reports it lacks one (older firmware). A mixed selection
      is accepted; its devices without the set fail one by one, with that reason, when the
      rollout reaches them. A device the gateway has not read yet gives no
      evidence either way, so it never causes a refusal.
    """
    from src.core.firmware.constants import APP_PROCESSOR
    from src.core.firmware.rules.bundle_rules import parse_bundle_id
    from src.core.firmware.use_cases.rollout_app import read_app_data

    if parse_bundle_id(target) is None:
        return (
            f"Application target {target!r} is not <app>@<version> "
            "(e.g. envsensor@0.3.0: an application name of [a-z0-9_] and a version of [A-Za-z0-9.+-])"
        )

    if firmware_provider is not None and not firmware_provider.has_firmware(APP_PROCESSOR, target):
        filename = target.replace("@", "-", 1) + ".fpk"
        return f"Application bundle {target} is not in the firmware library; upload {filename} first"

    if node_adapter is None or node_registry is None:
        return None
    read = 0
    capable = 0
    for node_id in node_ids:
        snapshot = node_adapter.get_node_by_id(node_id)
        node = node_registry.get(snapshot.device_id) if snapshot is not None else None
        if node is None or not node.get_feature_data(NODE_SET):
            continue
        read += 1
        if read_app_data(node) is not None:
            capable += 1
    if read == len(node_ids) and capable == 0:
        return (
            "None of the selected devices can run an application bundle: none reports the app feature set"
        )
    return None


def persist_rollout_status(db: Any, rollout_id: str, status: str) -> bool:
    """Record a rollout's lifecycle status durably.

    A pause kept only in memory would not survive a restart: the next deploy
    would rebuild the rollout from a row that still said ``active``, and it
    would resume triggering on its own.

    Returns:
        True if the write committed. Callers treat False as "the transition did
        not happen" — the same posture as ``persist_approved_stage``. A pause we
        cannot remember making is the failure this record exists to prevent, so
        reporting success for it would hide that failure in a quieter form. The
        operator sees the refusal and can act on it; the rollout is left in the
        state it was already in.
    """
    db_rollout = db.query(FirmwareRollout).filter_by(rollout_id=rollout_id).first()
    if db_rollout is None:
        log.error("Cannot record status %r for rollout %s: no database row", status, rollout_id)
        return False

    db_rollout.status = status
    try:
        db.commit()
    except Exception:
        db.rollback()
        log.exception("Failed to record status %r for rollout %s", status, rollout_id)
        return False
    return True


def persist_approved_stage(db: Any, rollout_id: str, stage_number: int) -> bool:
    """Record that *stage_number* is authorized to run, durably.

    Called on every stage release — operator approval and auto-advance alike —
    so a rebuild after a restart knows how far the rollout was allowed to get.
    Device progress is re-derived from the fleet on startup, but an approval
    leaves no trace on any device, so without this row the gate is lost.

    Returns:
        True if the write committed. Callers treat False as "the release did
        not happen": releasing a stage we cannot remember releasing is exactly
        the failure this record exists to prevent, and both callers are
        retried (the operator can click again, the orchestrator ticks again).
    """
    db_rollout = db.query(FirmwareRollout).filter_by(rollout_id=rollout_id).first()
    if db_rollout is None:
        log.error("Cannot record stage approval for rollout %s: no database row", rollout_id)
        return False

    db_rollout.approved_stage = stage_number
    try:
        db.commit()
    except Exception:
        db.rollback()
        log.exception("Failed to record stage %d approval for rollout %s", stage_number, rollout_id)
        return False
    return True


def persist_stage_timestamps(db: Any, rollout_id: str, serialized: list[dict[str, str | None]]) -> bool:
    """Store a rollout's per-stage clock.

    Unlike the approval, this is a record rather than a gate: losing it costs
    the hold duration and the soak window, not the gate itself, so callers log
    and carry on rather than refusing the transition that produced it.
    """
    db_rollout = db.query(FirmwareRollout).filter_by(rollout_id=rollout_id).first()
    if db_rollout is None:
        # Ordinarily means the rollout finalized and its row was deleted. Debug
        # rather than error so it is traceable if it ever repeats every tick.
        log.debug("No database row for rollout %s; stage timestamps not recorded", rollout_id)
        return False

    db_rollout.stage_timestamps = serialized
    try:
        db.commit()
    except Exception:
        db.rollback()
        log.exception("Failed to record stage timestamps for rollout %s", rollout_id)
        return False
    return True


def _compute_error_summary(rollout: RolloutState) -> dict[str, int]:
    """Count failures by error code across all devices."""
    counts: dict[str, int] = {}
    for device in rollout.devices.values():
        for proc in device.processors.values():
            if proc.error_code:
                counts[proc.error_code] = counts.get(proc.error_code, 0) + 1
    return counts


def _error_summary(devices: list[dict[str, Any]]) -> dict[str, int]:
    """Count each error code across a finished rollout's device results."""
    return dict(
        Counter(
            proc["error_code"] for device in devices for proc in device["processors"].values() if proc.get("error_code")
        )
    )


def history_entry_status(entry: Any, row: Any) -> dict[str, Any]:
    """Build a rollout-level status dict from a RolloutHistoryEntry.

    The devices and the creator come from the rollout's retained row, when it
    has one: the ring holds counts only, since a ring of every device of 200
    rollouts would cost a large site's gateway memory it does not have.
    """
    devices: list[dict[str, Any]] = (row.device_results if row is not None else None) or []
    completed = entry.devices_completed
    failed = entry.devices_failed
    total = entry.total_devices

    if entry.status == RolloutStatus.COMPLETED.value:
        overall_progress = 100.0
    elif total:
        overall_progress = round(100.0 * completed / total, 1)
    else:
        overall_progress = 0.0

    return {
        "rollout_id": entry.rollout_id,
        "status": entry.status,
        "created_at": entry.created_at,
        "node_ids": entry.node_ids,
        "firmware_targets": entry.firmware_targets,
        "stage_percentages": [],
        "current_stage": 0,
        "total_devices": total,
        "devices_completed": completed,
        "devices_failed": failed,
        "devices_in_progress": 0,
        "devices_awaiting_rejoin": 0,
        "failure_rate": (failed / total) if total else 0.0,
        "overall_progress": overall_progress,
        "max_retries": 0,
        "max_concurrent": 0,
        "soak_time_minutes": 0,
        "min_success_rate": None,
        "arm_timeout_sec": DEFAULT_ROLLOUT_ARM_TIMEOUT_SEC,
        "stages": [],
        "error_summary": _error_summary(devices),
        "devices": devices,
        "had_failures": failed > 0,
        # A finalized rollout is never holding for approval.
        "awaiting_approval": False,
        "holding_since": None,
        "auto_advance_stages": False,
        "created_by": (row.created_by if row is not None else None) or "unknown",
    }


def finalized_row_status(row: Any) -> dict[str, Any]:
    """Build a rollout-level status dict from a retained ``firmware_rollouts`` row.

    The database is the durable tier: the in-memory history ring is bounded by
    the process, so after a restart a finished rollout exists only as its row.
    Shapes it like the ring's entries so both tiers render identically.
    """
    completed = row.devices_completed or 0
    failed = row.devices_failed or 0
    total = len(row.node_ids or [])

    if row.status == RolloutStatus.COMPLETED.value:
        overall_progress = 100.0
    elif total:
        overall_progress = round(100.0 * completed / total, 1)
    else:
        overall_progress = 0.0

    return {
        "rollout_id": row.rollout_id,
        "status": row.status,
        "created_at": row.created_at,
        "node_ids": row.node_ids,
        "firmware_targets": row.firmware_targets,
        "stage_percentages": row.stage_percentages or [],
        "current_stage": 0,
        "total_devices": total,
        "devices_completed": completed,
        "devices_failed": failed,
        "devices_in_progress": 0,
        "devices_awaiting_rejoin": 0,
        "failure_rate": (failed / total) if total else 0.0,
        "overall_progress": overall_progress,
        "max_retries": row.max_retries,
        "max_concurrent": row.max_concurrent,
        "soak_time_minutes": row.soak_time_minutes,
        "min_success_rate": row.min_success_rate,
        "arm_timeout_sec": row.arm_timeout_sec,
        "stages": [],
        "error_summary": _error_summary(row.device_results or []),
        "devices": row.device_results or [],
        "had_failures": failed > 0,
        # A finalized rollout is never holding for approval.
        "awaiting_approval": False,
        "holding_since": None,
        "auto_advance_stages": row.auto_advance_stages,
        "created_by": row.created_by or "unknown",
    }


def finalized_row(db: Any, rollout_id: str) -> Any:
    """One retained terminal rollout row, or None."""
    try:
        row = db.query(FirmwareRollout).filter_by(rollout_id=rollout_id).first()
    except Exception:
        log.exception("Failed to read finalized rollout %s", rollout_id)
        return None
    return row if row is not None and row.status in _FINISHED_VALUES else None


def finalized_rows(db: Any) -> list[Any]:
    """Every retained terminal rollout row, newest first."""
    try:
        return (
            db.query(FirmwareRollout)
            .filter(FirmwareRollout.status.in_(_FINISHED_VALUES))
            .order_by(FirmwareRollout.finalized_at.desc())
            .all()
        )
    except Exception:
        log.exception("Failed to read finalized rollouts")
        return []


def live_status(rollout: RolloutState, store: Any) -> dict[str, Any]:
    """The full status of a live rollout."""
    return {
        "rollout_id": rollout.rollout_id,
        "node_ids": rollout.node_ids,
        "status": rollout.status.value,
        "total_devices": rollout.total_devices,
        "devices_completed": rollout.devices_completed,
        "devices_failed": rollout.devices_failed,
        "devices_in_progress": rollout.devices_in_progress,
        "devices_awaiting_rejoin": rollout.devices_awaiting_rejoin,
        "failure_rate": rollout.failure_rate,
        "overall_progress": rollout.overall_progress,
        "current_stage": rollout.current_stage,
        "firmware_targets": rollout.firmware_targets,
        "stage_percentages": rollout.stage_percentages,
        "auto_advance_stages": rollout.auto_advance_stages,
        "auto_pause_threshold": rollout.auto_pause_threshold,
        "trigger_timeout_sec": rollout.trigger_timeout_sec,
        "stall_timeout_sec": rollout.stall_timeout_sec,
        "max_retries": rollout.max_retries,
        "max_concurrent": rollout.max_concurrent,
        "soak_time_minutes": rollout.soak_time_minutes,
        "min_success_rate": rollout.min_success_rate,
        "arm_timeout_sec": rollout.arm_timeout_sec,
        "created_at": rollout.created_at,
        "created_by": rollout.created_by,
        "last_update_at": rollout.last_update_at,
        # Derived hold state (see firmware_rules.derive_awaiting_approval): a
        # staged rollout that finished a stage and is waiting on a human reads
        # as `active` on the wire, so the pair below is what tells a client the
        # orchestrator has stopped and why.
        "awaiting_approval": rollout.awaiting_approval,
        "holding_since": rollout.holding_since,
        "devices": [_build_device_dict(device, store) for device in rollout.devices.values()],
        "stages": [
            {
                "stage_number": stage.stage_number,
                "target_percentage": stage.target_percentage,
                "device_count": len(stage.device_ids),
                "approved_at": stage.approved_at,
                "completed_at": stage.completed_at,
                "soak_until": stage.soak_until,
            }
            for stage in rollout.stages
        ],
        "error_summary": _compute_error_summary(rollout),
        "had_failures": rollout.devices_failed > 0,
    }


def live_summary(rollout: RolloutState) -> dict[str, Any]:
    """A live rollout's line in the rollouts list."""
    return {
        "rollout_id": rollout.rollout_id,
        "status": rollout.status.value,
        "total_devices": rollout.total_devices,
        "devices_completed": rollout.devices_completed,
        "devices_failed": rollout.devices_failed,
        "devices_awaiting_rejoin": rollout.devices_awaiting_rejoin,
        "current_stage": rollout.current_stage,
        "total_stages": len(rollout.stages),
        "overall_progress": rollout.overall_progress,
        "firmware_targets": rollout.firmware_targets,
        "created_at": rollout.created_at,
        "had_failures": rollout.devices_failed > 0,
        # Same derivation as the detail response — the rollouts list is
        # where an operator first looks, so it must be able to say
        # "this one needs you" without opening the rollout.
        "awaiting_approval": rollout.awaiting_approval,
        "holding_since": rollout.holding_since,
    }


def history_summary(entry: Any) -> dict[str, Any]:
    """A history entry's line in the rollouts list."""
    return {
        "rollout_id": entry.rollout_id,
        "status": entry.status,
        "total_devices": entry.total_devices,
        "devices_completed": entry.devices_completed,
        "devices_failed": entry.devices_failed,
        "current_stage": 0,
        "total_stages": 0,
        "overall_progress": 100.0
        if entry.status == RolloutStatus.COMPLETED.value
        else (round(100.0 * entry.devices_completed / entry.total_devices, 1) if entry.total_devices else 0.0),
        "firmware_targets": entry.firmware_targets,
        "created_at": entry.created_at,
        "had_failures": entry.devices_failed > 0,
        "awaiting_approval": False,
        "holding_since": None,
    }


def finalized_summary(status: dict[str, Any]) -> dict[str, Any]:
    """A retained row's line in the rollouts list, from its ``finalized_row_status``."""
    return {
        "rollout_id": status["rollout_id"],
        "status": status["status"],
        "total_devices": status["total_devices"],
        "devices_completed": status["devices_completed"],
        "devices_failed": status["devices_failed"],
        "current_stage": 0,
        "total_stages": len(status["stage_percentages"]),
        "overall_progress": status["overall_progress"],
        "firmware_targets": status["firmware_targets"],
        "created_at": status["created_at"],
        "had_failures": status["had_failures"],
        "awaiting_approval": False,
        "holding_since": None,
    }


def rollback_from_live(rollout: Any) -> dict[str, Any]:
    """Rollback info from a live, in-memory rollout.

    The rollback target of each processor is the most common ``from_version``
    across the COMPLETED devices, leaving out any value equal to the target
    version (a rebuilt state can read ``from_version`` back as the version it
    updated to).
    """
    completed = [device for device in rollout.devices.values() if device.overall_status == ProcessorStatus.COMPLETED]
    if not completed:
        return {"status": "error", "message": "No completed devices to rollback"}

    original: dict[str, str] = {}
    for processor in rollout.firmware_targets:
        versions = [
            device.processors[processor].from_version
            for device in completed
            if processor in device.processors
            and device.processors[processor].from_version is not None
            and device.processors[processor].from_version != device.processors[processor].target_version
        ]
        if versions:
            original[processor] = Counter(versions).most_common(1)[0][0]

    from_version_available = bool(original)
    rollback_node_ids = [device.node_id for device in completed]

    return {
        "status": "success",
        "message": f"Rollback needed for {len(rollback_node_ids)} devices",
        "rollback_node_ids": rollback_node_ids,
        "original_firmware_targets": original,
        "from_version_available": from_version_available,
    }


def rollback_from_history(entry: Any) -> dict[str, Any]:
    """Degraded rollback info from a RolloutHistoryEntry.

    The ring entry carries counts but not per-device pre-update versions,
    so the operator selects versions manually in the wizard.
    """
    if entry.devices_completed == 0:
        return {"status": "error", "message": "No completed devices to rollback"}

    rollback_node_ids = list(entry.node_ids)

    return {
        "status": "success",
        "message": "Pre-update versions unavailable — select target versions manually",
        "rollback_node_ids": rollback_node_ids,
        "original_firmware_targets": {},
        "from_version_available": False,
    }
