# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pure business logic for firmware updates.

NO external dependencies (no database, no mesh, no API imports).
All functions are pure and testable without mocks.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from collections.abc import Iterable

from src.core.firmware.constants import BOOTLOADER_VERSION_SENTINEL, DEFAULT_ROLLOUT_STALL_TIMEOUT_SEC
from src.core.shared.clock import now

__all__ = [
    "compare_versions",
    "compute_stage_device_counts",
    "compute_success_rate",
    "derive_awaiting_approval",
    "derive_holding_since",
    "has_real_firmware_activity",
    "is_processor_timed_out",
    "should_retry_processor",
    "should_trigger_update",
    "strip_empty_stages",
    "version_matches",
]


def version_matches(version: Optional[float], target: float) -> bool:
    """Check if firmware version matches target using string comparison.

    Delegates to compare_versions() for reliable semantic version matching.
    The :g format strips trailing zeros (e.g., 1.10 -> "1.1").

    Args:
        version: Current version from device (can be None)
        target: Target version we're updating to

    Returns:
        True if versions match
    """
    if version is None:
        return False
    return compare_versions(f"{version:g}", f"{target:g}") == 0


def compare_versions(version_a: str, version_b: str) -> int:
    """Compare two firmware version strings.

    Args:
        version_a: First version (e.g., "1.0")
        version_b: Second version (e.g., "1.1")

    Returns:
        -1 if a < b, 0 if equal, 1 if a > b
    """

    def parse_version(v: str) -> tuple[Any, ...]:
        parts = v.split(".")
        return tuple(int(p) for p in parts)

    a_parts = parse_version(version_a)
    b_parts = parse_version(version_b)

    max_len = max(len(a_parts), len(b_parts))
    a_parts = a_parts + (0,) * (max_len - len(a_parts))
    b_parts = b_parts + (0,) * (max_len - len(b_parts))

    if a_parts < b_parts:
        return -1
    if a_parts > b_parts:
        return 1
    return 0


def should_trigger_update(
    current_version: Optional[str],
    target_version: str,
    is_online: bool,  # noqa: FBT001
    allow_downgrade: bool,  # noqa: FBT001
) -> bool:
    """Determine if a firmware update should be triggered.

    Args:
        current_version: Node's current firmware version (None if unknown)
        target_version: Target firmware version
        is_online: Whether the node is currently online
        allow_downgrade: Whether version downgrades are allowed

    Returns:
        True if update should be triggered
    """
    if not is_online:
        return False

    if current_version is None:
        return True

    if current_version == target_version:
        return False

    return not (not allow_downgrade and compare_versions(target_version, current_version) < 0)


def is_processor_timed_out(
    status: str,
    started_at: Optional[datetime],
    last_progress_at: Optional[datetime],
    trigger_timeout_sec: int = 30,
    stall_timeout_sec: int = DEFAULT_ROLLOUT_STALL_TIMEOUT_SEC,
) -> bool:
    """Check if a processor update has timed out.

    Args:
        status: Current processor status
        started_at: When the processor update started
        last_progress_at: Last progress change timestamp
        trigger_timeout_sec: Timeout waiting for first progress after trigger
        stall_timeout_sec: Timeout for stalled progress (no change)

    Returns:
        True if processor has timed out
    """
    if status != "in_progress":
        return False

    current_time = now()

    def elapsed(then: Optional[datetime]) -> float:
        if then is None:
            return 0
        if then.tzinfo is None:
            then = then.replace(tzinfo=UTC)
        return (current_time - then).total_seconds()

    # Stall detection: no progress change within stall_timeout
    if last_progress_at and elapsed(last_progress_at) > stall_timeout_sec:
        return True

    # Trigger timeout: started but no progress ever reported
    return bool(started_at and not last_progress_at and elapsed(started_at) > trigger_timeout_sec)


def should_retry_processor(
    status: str,
    failure_type: Optional[str],
    retry_count: int,
    max_retries: int,
    *,
    auto_retry_enabled: bool,
    auto_retry_delay_sec: int,
    completed_at: Optional[datetime],
    now: datetime,
) -> bool:
    """Determine if a failed processor should be retried.

    Args:
        status: Current processor status
        failure_type: "retryable" or "non_retryable"
        retry_count: Current retry count
        max_retries: Maximum retries allowed
        auto_retry_enabled: Master gate — if False, never retry
        auto_retry_delay_sec: Seconds that must elapse since completed_at before retry
        completed_at: When the processor entered its failed/timed_out state
        now: Current time (injected for testability)

    Returns:
        True if processor should be retried
    """
    if not auto_retry_enabled:
        return False
    if status not in ("failed", "timed_out"):
        return False
    if failure_type == "non_retryable":
        return False
    if retry_count >= max_retries:
        return False
    return completed_at is None or now >= completed_at + timedelta(seconds=auto_retry_delay_sec)


def has_real_firmware_activity(
    progress: int,
    current_version: Optional[float],
    target_version: float,
) -> bool:
    """Whether the device shows real firmware-update activity (it has started).

    State sync stamps the progress clock with it when a device acknowledges a
    request, so the bootloader-wedge watchdog starts from the ack.

    Activity is any of:
      * download progress reported (``progress > 0``),
      * the processor sitting in the bootloader awaiting DFU
        (``current_version == BOOTLOADER_VERSION_SENTINEL`` — DFU has started),
      * the device already reporting the target version (update applied).

    Args:
        progress: Firmware download progress (0-100) from node properties
        current_version: Current firmware version from node
        target_version: Target firmware version for this rollout

    Returns:
        True if node data shows real firmware activity
    """
    if progress > 0:
        return True
    if current_version == BOOTLOADER_VERSION_SENTINEL:
        return True
    return bool(version_matches(current_version, target_version))


def compute_stage_device_counts(total_devices: int, stage_percentages: list[int]) -> list[int]:
    """Compute per-stage device counts from cumulative percentages.

    Uses math.ceil for cumulative counts (aligned with frontend Math.ceil),
    then subtracts consecutive cumulatives for per-stage counts.

    Args:
        total_devices: Total number of devices in the rollout
        stage_percentages: Cumulative percentages (e.g. [5, 25, 100])

    Returns:
        Per-stage device counts (e.g. [1, 0, 0] for 1 device with [5, 25, 100])
    """
    counts: list[int] = []
    prev_cumulative = 0
    for pct in stage_percentages:
        cumulative = math.ceil(total_devices * pct / 100)
        counts.append(cumulative - prev_cumulative)
        prev_cumulative = cumulative
    return counts


def strip_empty_stages(stage_percentages: list[int], stage_device_counts: list[int]) -> tuple[list[int], list[int]]:
    """Remove stages with zero devices.

    Ensures the last remaining percentage is always 100.

    Args:
        stage_percentages: Cumulative percentages (e.g. [5, 25, 100])
        stage_device_counts: Per-stage device counts (e.g. [1, 0, 0])

    Returns:
        Tuple of (filtered percentages, filtered counts)
    """
    filtered_pcts: list[int] = []
    filtered_counts: list[int] = []
    for pct, count in zip(stage_percentages, stage_device_counts, strict=False):
        if count > 0:
            filtered_pcts.append(pct)
            filtered_counts.append(count)

    # Ensure last percentage is 100
    if filtered_pcts and filtered_pcts[-1] != 100:
        filtered_pcts[-1] = 100

    return filtered_pcts, filtered_counts


def derive_awaiting_approval(
    *,
    rollout_status: str,
    current_stage: int,
    total_stages: int,
    current_stage_complete: bool,
) -> bool:
    """Whether the rollout has stopped and needs a human to release the next stage.

    A staged rollout whose current stage has finished does not advance on its
    own unless auto-advance is configured: the orchestrator idles until
    ``approve_next_stage`` arrives. That wait is indistinguishable from a dead
    rollout unless it is named, so it is derived here once and emitted on the
    rollout status/summary responses for every client to render.

    Note that auto-advance is deliberately NOT part of the condition: an
    auto-advancing rollout still shows the state for the tick (or the soak /
    min-success window) it takes to release the gate, and the operator can
    still legitimately approve it early.

    Args:
        rollout_status: Rollout-level status value (``RolloutStatus``).
        current_stage: Zero-indexed current stage.
        total_stages: Number of stages after empty-stage stripping.
        current_stage_complete: Whether every device in the current stage has
            reached a terminal state (``StageState.is_complete``).

    Returns:
        True when the rollout is active, mid-pipeline, and stage-complete.
    """
    if rollout_status != "active":
        return False
    if current_stage >= total_stages - 1:
        return False
    return current_stage_complete


def derive_holding_since(
    *,
    awaiting_approval: bool,
    stage_completed_at: Optional[datetime],
    device_completion_times: Iterable[Optional[datetime]],
) -> Optional[datetime]:
    """When the current approval hold began, or None when not holding.

    Prefers the stage's own ``completed_at`` (stamped by the coordinator when
    the stage finishes). Falls back to the latest per-processor completion in
    the stage, which covers the two windows where the stage timestamp is not
    available: the moment between the last device finishing and the next
    orchestration tick, and a gateway restart (stage timestamps are in-memory
    only and are not rebuilt from the database).

    Args:
        awaiting_approval: Result of :func:`derive_awaiting_approval`.
        stage_completed_at: ``StageState.completed_at`` for the current stage.
        device_completion_times: ``completed_at`` of every processor belonging
            to the current stage's devices; None entries are ignored.

    Returns:
        The hold start instant, or None when the rollout is not holding (or
        nothing recorded a completion time).
    """
    if not awaiting_approval:
        return None
    if stage_completed_at is not None:
        return stage_completed_at
    recorded = [ts for ts in device_completion_times if ts is not None]
    return max(recorded) if recorded else None


def compute_success_rate(completed: int, total: int) -> float:
    """Compute success rate as a percentage.

    Returns 100.0 when total is 0 (empty stage passes the gate).

    Args:
        completed: Number of successfully completed devices
        total: Total number of devices in the stage

    Returns:
        Success rate as a percentage (0.0-100.0)
    """
    if total == 0:
        return 100.0
    return completed / total * 100
