# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A multicast update's rules: the order of its steps, who takes each, how an apply is judged,
and why a node that did not stage is not updated. Pure.

The apply touches only nodes that staged the step's image, and each kind is
applied by the word that installs a staged image without fetching anything:

* **the self-applied target**: ``commit = v``. The node commits the armed image
  whatever its goal holds, and on the new image clears its enrollment as met
  (``drop_stale_goal``). The commit is a one-shot, so it is written again while the
  node is still armed for it and online, at rejoin cadence, a few times at most.
* **a fed target**: ``goal = +v``. With the image staged the node feeds the coprocessor's
  DFU from its own slot. If it reports an error, or times out, the goal is withdrawn
  (``goal = 0``), so a node whose slot has lost the image does not go on to
  download it.
* **app**: ``app.set = "<app>@<version>"``. The node installs the bundle it holds and
  runs it on trial, keeping the old one if the trial fails, which latches until the
  goal changes.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from src.core.firmware.constants import COMMIT_REARM_DELAY_SEC, AppState, FwOtaState
from src.core.firmware.rules import version_matches
from src.core.firmware.rules.image_targets import IMAGE_TARGETS, processor_sequence
from src.core.mfota.entities import NotUpdatedReason
from src.core.mfota.rules import progress

if TYPE_CHECKING:
    from datetime import datetime

    from src.core.mfota.entities import ApplyRecord, NodeFacts

# A commit is one-shot: the node takes it on one poll or not at all. A node that
# rejoins still armed on the old image (its bootloader refused the new one, or the
# commit was lost) is told again, at the rollout's re-send interval
# (COMMIT_REARM_DELAY_SEC), up to this many times.
COMMIT_ATTEMPTS = 3


def step_order(targets: dict[str, str]) -> list[tuple[str, str]]:
    """The update's steps, ``(processor, version)``, in the rollout's order: the fed targets
    first, then the self-applied one, whose commit reboots the node, then the application, on
    the core it was built for. Unknown kinds raise."""
    sequence = processor_sequence()
    unknown = sorted(set(targets) - set(sequence))
    if unknown:
        raise ValueError(f"Multicast updates carry {', '.join(sequence)} only, not {', '.join(unknown)}")
    return [(p, targets[p]) for p in sequence if targets.get(p)]


def runs(node: NodeFacts, version: str) -> bool:
    """The node runs ``version`` of the facts' processor."""
    cur = node.cur
    if node.processor == "app":
        return cur == version
    return isinstance(cur, int | float) and version_matches(cur, float(version))


def takes_step(node: NodeFacts, version: str) -> bool:
    """Whether a node still in the update takes this step: it does not run the version
    already, and (for a bundle) it runs applications at all. A node not read yet takes it."""
    if node.processor == "app" and node.runs_apps is False:
        return False
    return not runs(node, version)


def not_staged_reason(node: NodeFacts, version: str) -> tuple[NotUpdatedReason, str, int]:
    """Why a step's node did not stage when its sending ended: the reason, in words, and its pct."""
    pct = progress.pct_held(node, version)
    if not node.online:
        return NotUpdatedReason.OFFLINE, "offline" if pct == 0 else f"offline at {pct} %", pct
    if not progress.is_enrolled(node, version):
        return NotUpdatedReason.NOT_ENROLLED, "never took the enrollment", pct
    if node.state == (AppState.FAILED if node.processor == "app" else FwOtaState.ERROR):
        return NotUpdatedReason.RECEIVE_ERROR, progress.state_label(node, version), pct
    if pct == 0:
        return NotUpdatedReason.NEVER_RECEIVED, "never received any of it", pct
    return NotUpdatedReason.STALLED, f"stalled at {pct} %", pct


class Verdict(str, Enum):
    APPLIED = "applied"
    DUE = "due"
    """The apply word should be written now."""
    WORKING = "working"
    """Written; the node is installing, rebooting or rejoining."""
    WAITING = "waiting"
    """Not written yet: the node is offline, or the apply is at its concurrency limit."""
    FAILED = "failed"
    TIMEOUT = "timeout"


@dataclass(frozen=True)
class ApplyJudgement:
    verdict: Verdict
    detail: str | None = None


def judge_apply(
    node: NodeFacts,
    version: str,
    record: ApplyRecord | None,
    *,
    at: datetime,
    since: datetime,
    timeout_s: float,
) -> ApplyJudgement:
    """Where one staged node's apply stands.

    ``record`` is None until the apply word is written; ``since`` is when the
    step's apply began. ``timeout_s`` bounds each node from its first write,
    and a node that stays offline before it could be written from ``since``. An
    online node waiting its turn (the concurrency limit) never times out.
    """
    if runs(node, version):
        return ApplyJudgement(Verdict.APPLIED)
    if record is None:
        # Not told yet. Online, it is due (or waits its turn); offline, it waits
        # for the node, but not past the timeout.
        if node.online:
            return ApplyJudgement(Verdict.DUE)
        if (at - since).total_seconds() >= timeout_s:
            return ApplyJudgement(Verdict.TIMEOUT, "offline while waiting to apply")
        return ApplyJudgement(Verdict.WAITING)
    failed = _failure(node, version)
    if failed is not None:
        return ApplyJudgement(Verdict.FAILED, failed)
    if (at - record.first_written_at).total_seconds() >= timeout_s:
        what = "the new application" if node.processor == "app" else "the new image"
        return ApplyJudgement(
            Verdict.TIMEOUT, f"did not come back on {what}" if not node.online else f"never reported {what}"
        )
    resend_due = (at - record.last_written_at).total_seconds() >= COMMIT_REARM_DELAY_SEC
    if IMAGE_TARGETS.applies_self(node.processor) and node.online and _still_armed(node, version) and resend_due:
        if record.writes >= COMMIT_ATTEMPTS:
            return ApplyJudgement(Verdict.FAILED, f"still on the old image after {record.writes} commits")
        return ApplyJudgement(Verdict.DUE)
    return ApplyJudgement(Verdict.WORKING)


def _still_armed(node: NodeFacts, version: str) -> bool:
    return node.state == FwOtaState.ARMED and node.armed is not None and version_matches(node.armed, float(version))


def _failure(node: NodeFacts, version: str) -> str | None:
    """What the node reports as the failure of this apply, or None."""
    if node.processor == "app":
        # Only a failure of this goal counts: until the node echoes it, a FAILED
        # state belongs to whatever it held before.
        if node.goal == version and node.state == AppState.FAILED:
            words = progress.error_words(node)
            if words.startswith("trial "):
                return f"failed its trial ({words.removeprefix('trial ')}); kept the application it had"
            return f"install failed ({words})"
        return None
    if node.state == FwOtaState.ERROR:
        return f"install failed ({progress.error_words(node)})"
    return None
