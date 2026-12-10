# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The rollout's ``app`` processor: an application bundle on a node.

The image targets are images with float versions in ``node``; an application is a
bundle the node fetches, verifies, installs and runs on a trial by itself, told
only which one the gateway wants. Everything the rollout engine does
differently for it lives here, and the engine calls in at four points: sync,
trigger, the already-on-target check, and the rebuild after a restart.

The node's ``app`` feature set (key 13, current firmware only):

* ``set`` — the goal, ``"<app>@<version>"``, written by the gateway (here);
* ``cur`` — the running bundle, ``""`` for none;
* ``sta`` — ``AppState``: DOWNLOADING → VERIFYING → INSTALLING → TRIAL while it
  works, then ACTIVE (``cur`` is the goal) or FAILED (rolled back; ``err``
  says why);
* ``err`` — ``AppError``.

The rules this module holds:

* **Judge only the goal.** The node echoes ``set``. A report whose ``set`` is
  not this rollout's target describes some other goal — the previous one, or a
  reinstall the node started by itself after a core update formatted its file
  system — so it acknowledges nothing and fails nothing. Completion needs no
  such gate: ``cur`` equal to the target is the answer whatever ``set`` says.
* **A failed goal is retried by changing it.** The node does not try a goal it
  failed again until ``set`` changes. So before writing a goal the node reports
  having failed, the trigger writes ``set = ""`` and waits until the node echoes
  that, then writes the goal on a later tick. That covers every retry path at
  once — the automatic retry, the operator's retry, the rejoin recovery, and a
  rollout created over a node already holding the failed goal.
* **No commit, no reboot.** The trial is the node's own; there is no arm
  barrier and no reboot grace.
"""

from __future__ import annotations

import logging
from typing import Any

from src.core.firmware.constants import APP_PROCESSOR, APP_WORKING_STATES, AppState
from src.core.firmware.error_codes import FirmwareErrorCode, map_app_error
from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    ProcessorState,
    ProcessorStatus,
    RolloutState,
)
from src.core.firmware.use_cases.rollout_constants import APP_CLEAR_RESEND_SEC
from src.core.shared.clock import now

log = logging.getLogger(__name__)

APP_FEATURE = "app"

#: Display progress for each state the node reports while it works.
_PROGRESS_BY_STATE: dict[int, int] = {
    AppState.DOWNLOADING: 20,
    AppState.VERIFYING: 40,
    AppState.INSTALLING: 60,
    AppState.TRIAL: 80,
}


def is_app(processor: str) -> bool:
    return processor == APP_PROCESSOR


def read_app_data(node: Any) -> dict[str, Any] | None:
    """The node's ``app`` feature data, or None if it has never reported the set."""
    if node is None:
        return None
    data = node.get_feature_data(APP_FEATURE)
    return data if data is not None else None


def _sta(app_data: dict[str, Any]) -> int | None:
    raw = app_data.get("sta")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def app_reports_target(app_data: dict[str, Any] | None, target: str) -> bool:
    """Whether the node runs *target*: ``cur`` is it, and nothing says it failed.

    A FAILED state beside ``cur == target`` can only belong to some other goal
    (the node never installs a goal equal to what it runs), so it does not
    count against the answer once the node also holds the target as its goal.
    """
    if not app_data or app_data.get("cur") != target:
        return False
    if _sta(app_data) == AppState.HOLD:
        return False  # installed, but the safe hold runs in its place (app_held_target)
    return _sta(app_data) != AppState.FAILED or app_data.get("set") == target


def app_held_target(app_data: dict[str, Any] | None, target: str) -> bool:
    """Whether the node installed *target* and then put it in its safe hold.

    The application passed its trial and then failed again and again (a
    crash loop, ``app.err``), so the node runs its safe hold in its place and
    gives the application one more run an hour (``app.holdTry``). The goal is
    installed but the application does not run: not a completed update.
    """
    if not app_data:
        return False
    return app_data.get("cur") == target and _sta(app_data) == AppState.HOLD


def app_holds_failed_goal(app_data: dict[str, Any] | None, target: str) -> bool:
    """Whether the node reports having failed *target* as its goal.

    Such a node will not try it again until ``set`` changes.
    """
    if not app_data:
        return False
    return app_data.get("set") == target and _sta(app_data) == AppState.FAILED


def rebuild_app_status(app_data: dict[str, Any] | None, target: str) -> ProcessorStatus:
    """Reconstruct the app processor's status from what the node reports.

    Done if the node runs the target; in progress if it is working on it;
    otherwise PENDING, and the trigger takes it from there (clearing first a
    goal the node failed).
    """
    if app_reports_target(app_data, target):
        return ProcessorStatus.COMPLETED
    if app_held_target(app_data, target):
        return ProcessorStatus.IN_PROGRESS  # the next report fails it (sync_app_processor)
    if app_data and app_data.get("set") == target and _sta(app_data) in APP_WORKING_STATES:
        return ProcessorStatus.IN_PROGRESS
    return ProcessorStatus.PENDING


def _complete(rollout: RolloutState, device: DeviceRolloutState, proc: ProcessorState, event_log: Any) -> None:
    proc.status = ProcessorStatus.COMPLETED
    proc.completed_at = now()
    proc.progress_percent = 100
    proc.next_retry_at = None
    proc.app_goal_cleared_at = None
    log.info("Processor app completed for device %s (%s)", device.node_id, proc.target_version)
    if event_log:
        event_log.record(
            job_id=rollout.rollout_id,
            event_type="device_completed",
            details={
                "device_id": device.node_id,
                "processor": APP_PROCESSOR,
                "final_version": proc.target_version,
            },
        )


def sync_app_processor(
    rollout: RolloutState,
    device: DeviceRolloutState,
    proc: ProcessorState,
    node: Any,
    event_log: Any = None,
) -> None:
    """Fold one fresh report of the node's ``app`` set into an IN_PROGRESS app processor."""
    app_data = read_app_data(node)
    if app_data is None:
        # Triggered, and the node has stopped reporting the set it had: nothing
        # to judge. The stall timeout covers a node that never comes back to it.
        return

    target = proc.target_version
    cur = app_data.get("cur")
    proc.current_version = cur if isinstance(cur, str) and cur else None

    if app_reports_target(app_data, target):
        _complete(rollout, device, proc, event_log)
        return

    if app_data.get("set") != target:
        # Not yet echoing our goal (the write is still on its way), or working
        # on another one — the reinstall a node starts by itself after a core
        # update formats its file system. Neither says anything about ours.
        return

    state = _sta(app_data)
    if state is None:
        return
    previous = proc.last_reported_state
    proc.last_reported_state = state

    if not proc.target_acked and state in APP_WORKING_STATES:
        proc.target_acked = True
        log.info("[%s] app reported state %d — node took the goal %s", device.node_id, state, target)
        if event_log:
            event_log.record(
                job_id=rollout.rollout_id,
                event_type="device_ack",
                details={
                    "device_id": device.node_id,
                    "processor": APP_PROCESSOR,
                    "reason": "reported_app_state",
                    "reported_state": state,
                    "target_version": target,
                },
            )

    if state in APP_WORKING_STATES:
        progress = _PROGRESS_BY_STATE.get(state, proc.progress_percent)
        if state != previous or progress != proc.progress_percent:
            proc.last_progress_at = now()
        elif state == AppState.TRIAL:
            # The trial is bounded by the node's own timer (the bundle's
            # "trial", up to 600 s), which ends it in ACTIVE or TRIAL_TIMEOUT.
            # A rollout stall window shorter than that must not judge it.
            proc.last_progress_at = now()
        proc.progress_percent = progress
        proc.progress_samples.append((now(), progress))
        return

    held = state == AppState.HOLD and app_held_target(app_data, target)
    if (state == AppState.FAILED or held) and previous != state:
        raw_err = int(app_data.get("err", 0) or 0)
        code, reason, retryable = map_app_error(raw_err)
        proc.status = ProcessorStatus.FAILED
        proc.error_code = code.value
        proc.error_message = (
            f"APP {target} installed, then failed: {reason} (app.err={raw_err}); the safe hold runs in its place"
            if held
            else f"APP install of {target} failed: {reason} (app.err={raw_err}); the node rolled back"
        )
        proc.failure_type = "retryable" if retryable else "non_retryable"
        proc.completed_at = now()
        log.warning("[%s] app install of %s failed: %s (app.err=%d)", device.node_id, target, reason, raw_err)
        if event_log:
            event_log.record(
                job_id=rollout.rollout_id,
                event_type="device_reported_app_error",
                details={
                    "device_id": device.node_id,
                    "processor": APP_PROCESSOR,
                    "app_err": raw_err,
                    "reason": reason,
                    "error_code": code.value,
                    "retryable": retryable,
                },
            )


def mark_app_unsupported(
    rollout: RolloutState,
    device: DeviceRolloutState,
    proc: ProcessorState,
    event_log: Any,
) -> None:
    """Fail the app processor of a node that has no ``app`` feature set.

    Terminal and not retryable: a node without the set never runs an application.
    """
    proc.status = ProcessorStatus.FAILED
    proc.error_code = FirmwareErrorCode.APP_UNSUPPORTED.value
    proc.error_message = (
        "No application support: the node reports no app feature set, so it cannot run an application bundle"
    )
    proc.failure_type = "non_retryable"
    proc.completed_at = now()
    proc.next_retry_at = None
    log.warning("App target %s skipped for %s: no app feature set", proc.target_version, device.node_id)
    if event_log:
        event_log.record(
            job_id=rollout.rollout_id,
            event_type="device_trigger_failed",
            details={
                "device_id": device.node_id,
                "processor": APP_PROCESSOR,
                "reason": "app_unsupported",
            },
        )


def app_goal_write(target: str) -> dict[str, dict[str, Any]]:
    """The property write that sets a node's application goal."""
    return {APP_FEATURE: {"set": target}}


def needs_goal_cleared(proc: ProcessorState, app_data: dict[str, Any] | None) -> bool:
    """Whether the trigger must clear the node's goal before writing the target.

    True while the node reports having failed the target as its goal. Also
    True while a clear we wrote is not yet echoed — the goal must not follow it
    until the node has seen the empty goal, or the two writes collapse into
    one and the node never sees ``set`` change.
    """
    if app_holds_failed_goal(app_data, proc.target_version):
        return True
    return proc.app_goal_cleared_at is not None and app_data is not None and app_data.get("set") not in ("", None)


def clear_is_due(proc: ProcessorState) -> bool:
    """Whether to (re)write ``set = ""``: never written, or not echoed in time."""
    sent = proc.app_goal_cleared_at
    return sent is None or (now() - sent).total_seconds() >= APP_CLEAR_RESEND_SEC
