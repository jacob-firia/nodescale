# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Campaign progress, derived from each enrolled node's polled progress and state
(the campaign's image target's properties), or for a bundle its ``app`` set's
``pct`` / ``sta`` / ``err``.

These are the numbers behind the operator's stop decision. The one
inference offered is a sentence -- "the last pass staged N; M are still gaining;
S are stalled" -- not a projection. Pure functions.
"""

from __future__ import annotations

from statistics import median
from typing import TYPE_CHECKING

from src.core.firmware.constants import AppError, AppState, FwOtaError, FwOtaState
from src.core.firmware.rules import version_matches
from src.core.firmware.rules.image_targets import IMAGE_TARGETS
from src.core.mfota.schemas import Bucket, MulticastBucketCounts, MulticastDepthTier

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import datetime

    from src.core.mfota.entities import NodeFacts


def _is_app(node: NodeFacts) -> bool:
    return node.processor == "app"


def is_enrolled(node: NodeFacts, version: str) -> bool:
    """The node has echoed the enrollment goal ``fw*set = -v`` (a bundle's: ``app.set = "-<app>@<version>"``)."""
    if _is_app(node):
        return node.goal == f"-{version}"
    return isinstance(node.goal, int | float) and node.goal < 0 and version_matches(-node.goal, float(version))


def is_staged(node: NodeFacts, version: str) -> bool:
    """ARMED with the campaign's image. The self-applied target names the image it holds (its
    armed property); a fed one has no such property, and its ARMED means staged for ``|goal|``. A
    bundle is STAGED, which the node reports only for the bundle it is enrolled for."""
    if _is_app(node):
        return node.state == AppState.STAGED and is_enrolled(node, version)
    if node.state != FwOtaState.ARMED:
        return False
    if IMAGE_TARGETS.applies_self(node.processor):
        held = node.armed
    else:
        held = abs(node.goal) if isinstance(node.goal, int | float) else None
    return held is not None and version_matches(held, float(version))


def is_applied(node: NodeFacts, version: str) -> bool:
    """The node runs the campaign's version and its apply rollout rewrote the goal to ``+v``.

    A node still enrolled (``-v``) is judged by its receiver even when it already runs the
    version: the firmware assembles and stages the image regardless, so its ``fw*pct`` is real.
    """
    if _is_app(node):
        return node.cur == version and not is_enrolled(node, version)
    cur = node.cur
    return isinstance(cur, int | float) and version_matches(cur, float(version)) and not is_enrolled(node, version)


def is_done(node: NodeFacts, version: str) -> bool:
    return is_applied(node, version) or is_staged(node, version)


def pct_held(node: NodeFacts, version: str) -> int:
    """Percent of the image the node holds: 100 once staged or applied, else its reported pct."""
    if is_done(node, version):
        return 100
    if not is_enrolled(node, version) or node.pct is None:
        return 0
    return max(0, min(99, int(node.pct)))


def bucket(node: NodeFacts, version: str) -> Bucket:
    if is_applied(node, version):
        return "applied"
    if is_staged(node, version):
        return "staged"
    if not is_enrolled(node, version):
        return "pending"
    if _failed(node):
        return "error"
    pct = pct_held(node, version)
    if pct == 0:
        return "silent"
    if pct < 50:
        return "low"
    if pct < 90:
        return "mid"
    return "high"


def state_label(node: NodeFacts, version: str) -> str:
    """What the node's receiver is doing, from ``fw*sta`` / ``fw*err`` -- not how much it holds."""
    if is_applied(node, version):
        return f"Running {version}" if _is_app(node) else f"Running v{version}"
    if is_staged(node, version):
        return "Staged"
    if not is_enrolled(node, version):
        return "Enrollment pending"
    if _is_app(node):
        match node.state:
            case AppState.DOWNLOADING:
                return "Receiving"
            case AppState.FAILED:
                return f"Error: {_app_error_label(node.error)}"
            case _:
                return "Enrolled, not receiving"
    match node.state:
        case FwOtaState.DOWNLOADING:
            return "Receiving"
        case FwOtaState.COMMITTING:
            return "Applying"
        case FwOtaState.ERROR:
            return f"Error: {_error_label(node.error)}"
        case FwOtaState.IDLE:
            return "Enrolled, not receiving"
        case _:
            return "Unknown"


def error_words(node: NodeFacts) -> str:
    """The node's reported error code (``fw*err``, or a bundle's ``app.err``) in words."""
    return _app_error_label(node.error) if _is_app(node) else _error_label(node.error)


def _failed(node: NodeFacts) -> bool:
    return node.state == (AppState.FAILED if _is_app(node) else FwOtaState.ERROR)


def _app_error_label(raw: int | None) -> str:
    try:
        err = AppError(raw if raw is not None else -1)
    except ValueError:
        return f"code {raw}"
    return err.name.replace("_", " ").lower()


def _error_label(raw: int | None) -> str:
    try:
        err = FwOtaError(raw if raw is not None else -1)
    except ValueError:
        return f"code {raw}"
    return err.name.replace("_", " ").lower()


def bucket_counts(nodes: Iterable[NodeFacts], version: str) -> MulticastBucketCounts:
    counts = MulticastBucketCounts()
    for node in nodes:
        b = bucket(node, version)
        setattr(counts, b, getattr(counts, b) + 1)
    return counts


def fleet_fraction(nodes: list[NodeFacts], version: str) -> float:
    """Fleet fragments held: sum(held) / (enrolled x K), as a fraction."""
    if not nodes:
        return 0.0
    return sum(pct_held(n, version) for n in nodes) / (100.0 * len(nodes))


def gainers(nodes: Iterable[NodeFacts], version: str, pass_start_pct: dict[str, int]) -> list[str]:
    """Nodes whose held fraction rose since the pass began."""
    return [n.node_id for n in nodes if pct_held(n, version) > pass_start_pct.get(n.node_id, 0)]


def stalled(
    nodes: Iterable[NodeFacts], version: str, last_pass_gainers: Iterable[str], passes_completed: int
) -> list[str]:
    """Neither staged nor applied, and no gain over the last full pass: TFTP candidates, or unreachable."""
    if passes_completed == 0:
        return []
    gained = set(last_pass_gainers)
    return [n.node_id for n in nodes if not is_done(n, version) and n.node_id not in gained]


def depth_tiers(nodes: Iterable[NodeFacts], version: str) -> list[MulticastDepthTier]:
    """Median held percent per hop depth -- where loss shows."""
    by_depth: dict[int | None, list[int]] = {}
    for n in nodes:
        by_depth.setdefault(n.depth, []).append(pct_held(n, version))
    ordered = sorted(by_depth, key=lambda d: (d is None, d or 0))
    return [MulticastDepthTier(depth=d, nodes=len(by_depth[d]), median_pct=float(median(by_depth[d]))) for d in ordered]


def oldest_report_s(nodes: Iterable[NodeFacts], now: datetime) -> float | None:
    """Age of the stalest last poll: progress is only as current as this."""
    ages = [(now - n.last_seen).total_seconds() for n in nodes if n.last_seen is not None]
    return max(ages) if ages else None


def outcome_summary(counts: MulticastBucketCounts, *, enrolled: int, passes: int, version: str) -> str:
    """What a stopped campaign achieved, node by node."""
    not_staged = enrolled - counts.applied - counts.staged
    return (
        f"Stopped after {passes} {'pass' if passes == 1 else 'passes'}: "
        f"{counts.applied} of {enrolled} running {version}; "
        f"{counts.staged} staged, waiting to apply; "
        f"{not_staged} did not stage."
    )


def stop_summary(*, staged_by_pass: list[int], gaining: int, stalled_count: int) -> str:
    """The rule of thumb shown beside the numbers."""
    if not staged_by_pass:
        return "The first pass is still running."
    previous = staged_by_pass[-2] if len(staged_by_pass) > 1 else 0
    return (
        f"The last pass staged {staged_by_pass[-1] - previous}; "
        f"{gaining} {'is' if gaining == 1 else 'are'} still gaining; "
        f"{stalled_count} {'is' if stalled_count == 1 else 'are'} stalled."
    )
