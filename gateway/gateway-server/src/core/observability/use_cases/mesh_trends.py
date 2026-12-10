# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Mesh trend series over two history layers.

The mesh health page offers three ranges, and they are not served the same way:

* **3 h** reads the *fine* layer — ``MeshGateway.poll_cycle_history`` (one record
  per poll cycle, ~6-7 s apart) for the fleet counts, and
  ``PerformanceMonitor``'s completed 60 s windows for latency. Both are in
  memory and both vanish on restart.
* **24 h / 7 d** read the *rollup* layer — the ``mesh_rollups`` table, which is
  written every ten minutes and survives restarts.

The page has to say which one answered. A chart that silently switches from
per-poll detail to ten-minute averages, keeping the same axis and the same
smoothness, is telling the reader that the world got calmer. Saying so is an
honesty rule, and ``resolution_note`` is where it comes from — not frontend copy
that can drift away from the query that produced the numbers.

Everything here is a pure function over already-fetched data. The counting in
this file is the same counting that was wrong for the life of the ``mesh_stats``
channel, and it is wrong in ways that look healthy, so it is kept testable
without a gateway, a database, or a clock.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from src.core.observability.mesh_rollup import MeshRollup

#: A gap is drawn when consecutive points are further apart than this many bins.
#: Two, not one: a tick that merely ran late is not an outage, and drawing every
#: late tick as a hole would train the reader to ignore the holes.
GAP_BIN_FACTOR = 2

FINE_NOTE = "Per-poll detail, binned to one minute. Kept in memory for about three hours and cleared by a restart."
ROLLUP_NOTE = "Ten-minute averages. Per-poll detail is only kept for about three hours; longer ranges are rolled up."


@dataclass(frozen=True, slots=True)
class RangeSpec:
    """One selectable range and the layer that can answer it."""

    span: timedelta
    source: str  # "fine" | "rollup"
    bin_seconds: int
    note: str


RANGE_SPECS: dict[str, RangeSpec] = {
    "3h": RangeSpec(timedelta(hours=3), "fine", 60, FINE_NOTE),
    "24h": RangeSpec(timedelta(hours=24), "rollup", 600, ROLLUP_NOTE),
    "7d": RangeSpec(timedelta(days=7), "rollup", 600, ROLLUP_NOTE),
}

DEFAULT_RANGE = "3h"


@dataclass(frozen=True, slots=True)
class MeshTrendPoint:
    """One point on every trendline, at whatever resolution answered."""

    ts: datetime
    success_pct: float | None = None
    latency_p50_ms: float | None = None
    latency_p95_ms: float | None = None
    #: Nodes that answered in this bin. Named for what was measured rather than
    #: "online", which is a status the mesh assigns and this is not.
    nodes_answering: int | None = None
    #: Measured seconds between poll cycles. Only the fine layer has it: the
    #: rollups are per-node and cycle time is a fleet number, so the chart says
    #: so rather than drawing a flat line across a range that never stored it.
    cycle_seconds: float | None = None


@dataclass(frozen=True, slots=True)
class MeshTrendNodeRow:
    """One node's reliability over the selected range."""

    node_id: str
    range_polls: int = 0
    range_success_pct: float | None = None
    rssi_avg_pct: int | None = None
    rssi_worst_pct: int | None = None
    latency_p50_ms: float | None = None
    latency_p95_ms: float | None = None


@dataclass(frozen=True, slots=True)
class MeshTrendGap:
    """A stretch with no data. Rendered, never interpolated across."""

    start: datetime
    end: datetime


@dataclass(frozen=True, slots=True)
class MeshTrends:
    """Everything the mesh health page charts for one range."""

    range_key: str
    resolution: str
    resolution_note: str
    since: datetime
    points: list[MeshTrendPoint] = field(default_factory=list)
    nodes: list[MeshTrendNodeRow] = field(default_factory=list)
    gaps: list[MeshTrendGap] = field(default_factory=list)


def _floor_to_bin(ts: datetime, bin_seconds: int) -> datetime:
    """Snap a timestamp down to its bin boundary."""
    epoch_seconds = int(ts.replace(tzinfo=ts.tzinfo or UTC).timestamp())
    return datetime.fromtimestamp(epoch_seconds - (epoch_seconds % bin_seconds), tz=UTC)


def _pct(numerator: int, denominator: int) -> float | None:
    """Percent, or None when there is nothing to divide.

    None rather than zero, everywhere: a node that was never polled and a node
    that answered nothing are different facts, and only one of them is an
    outage.
    """
    return round(numerator / denominator * 100, 1) if denominator > 0 else None


def build_fine_points(
    cycles: Iterable[Mapping[str, Any]],
    windows: Iterable[Any],
    *,
    since: datetime,
    bin_seconds: int = 60,
) -> list[MeshTrendPoint]:
    """Bin the in-memory layers into one series.

    Fleet counts come from ``poll_cycle_history`` rather than from the stats
    windows, because that ring counts what the nodes actually returned — the
    measurement this switched to after a derived one read as
    healthy through an outage. Latency comes from the stats windows, which are
    the only place per-poll latency is aggregated at all.

    ``cycle_seconds`` is the mean interval between the cycles in a bin. The
    gateway stores a *timestamp* per cycle, not a duration, so the duration is
    the successive delta and nothing else has to record it.
    """
    binned: dict[datetime, dict[str, Any]] = {}

    previous_ts: float | None = None
    for cycle in sorted(cycles, key=lambda c: c.get("ts", 0.0)):
        raw_ts = cycle.get("ts")
        if raw_ts is None:
            continue
        moment = datetime.fromtimestamp(raw_ts, tz=UTC)
        delta = raw_ts - previous_ts if previous_ts is not None else None
        previous_ts = raw_ts
        if moment < since:
            continue  # still worth walking, so the first in-range delta is real
        slot = binned.setdefault(
            _floor_to_bin(moment, bin_seconds),
            {"polled": 0, "successes": 0, "answering": 0, "deltas": []},
        )
        slot["polled"] += cycle.get("polled", 0)
        slot["successes"] += cycle.get("successes", 0)
        slot["answering"] = max(slot["answering"], cycle.get("successes", 0))
        if delta is not None and delta > 0:
            slot["deltas"].append(delta)

    for window in windows:
        moment = window.timestamp
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        if moment < since:
            continue
        slot = binned.setdefault(
            _floor_to_bin(moment, bin_seconds),
            {"polled": 0, "successes": 0, "answering": 0, "deltas": []},
        )
        for stats in window.nodes.values():
            latency = stats.get("poll_latency_ms")
            requests = stats.get("requests") or 0
            if not latency or requests <= 0:
                continue
            slot.setdefault("lat_p50", 0.0)
            slot.setdefault("lat_p95", 0.0)
            slot.setdefault("lat_weight", 0)
            slot["lat_p50"] += latency.get("p50", 0.0) * requests
            slot["lat_p95"] += latency.get("p95", 0.0) * requests
            slot["lat_weight"] += requests

    points = []
    for ts in sorted(binned):
        slot = binned[ts]
        weight = slot.get("lat_weight", 0)
        deltas = slot["deltas"]
        points.append(
            MeshTrendPoint(
                ts=ts,
                success_pct=_pct(slot["successes"], slot["polled"]),
                latency_p50_ms=round(slot["lat_p50"] / weight, 1) if weight else None,
                latency_p95_ms=round(slot["lat_p95"] / weight, 1) if weight else None,
                nodes_answering=slot["answering"] or None,
                cycle_seconds=round(sum(deltas) / len(deltas), 1) if deltas else None,
            )
        )
    return points


def build_rollup_points(rollups: Iterable[MeshRollup]) -> list[MeshTrendPoint]:
    """Collapse per-node rollup rows into one fleet point per bucket.

    Success is re-derived from the summed poll and response counts rather than
    averaged from the per-node percentages: a mean of percentages weights a node
    polled twice the same as one polled forty times, which is how a single
    struggling node drags a healthy fleet's line down.
    """
    buckets: dict[datetime, dict[str, Any]] = {}
    for rollup in rollups:
        slot = buckets.setdefault(
            rollup.bucket_start,
            {"polls": 0, "responses": 0, "answering": 0, "p50": 0.0, "p95": 0.0, "weight": 0},
        )
        slot["polls"] += rollup.polls
        slot["responses"] += rollup.responses
        if rollup.responses > 0:
            slot["answering"] += 1
        if rollup.latency_p50_ms is not None and rollup.polls > 0:
            slot["p50"] += rollup.latency_p50_ms * rollup.polls
            slot["p95"] += (rollup.latency_p95_ms or 0.0) * rollup.polls
            slot["weight"] += rollup.polls

    points = []
    for ts in sorted(buckets):
        slot = buckets[ts]
        weight = slot["weight"]
        points.append(
            MeshTrendPoint(
                ts=ts if ts.tzinfo else ts.replace(tzinfo=UTC),
                success_pct=_pct(slot["responses"], slot["polls"]),
                latency_p50_ms=round(slot["p50"] / weight, 1) if weight else None,
                latency_p95_ms=round(slot["p95"] / weight, 1) if weight else None,
                nodes_answering=slot["answering"] or None,
                # Deliberately absent: cycle time is a fleet measurement and the
                # rollups are per-node, so this range never stored one.
                cycle_seconds=None,
            )
        )
    return points


def build_rollup_node_rows(rollups: Iterable[MeshRollup]) -> list[MeshTrendNodeRow]:
    """Per-node reliability over the range, worst first.

    Worst first because the list is read to find the problem, not to admire the
    healthy rows. Nodes never polled in the range sort last — they are a
    different question from nodes polled and silent.
    """
    per_node: dict[str, dict[str, Any]] = {}
    for rollup in rollups:
        slot = per_node.setdefault(
            rollup.node_id,
            {"polls": 0, "responses": 0, "rssi_sum": 0, "rssi_n": 0, "worst": None, "p50": 0.0, "p95": 0.0, "w": 0},
        )
        slot["polls"] += rollup.polls
        slot["responses"] += rollup.responses
        if rollup.rssi_avg_pct is not None and rollup.rssi_samples > 0:
            slot["rssi_sum"] += rollup.rssi_avg_pct * rollup.rssi_samples
            slot["rssi_n"] += rollup.rssi_samples
        if rollup.rssi_worst_pct is not None:
            slot["worst"] = (
                rollup.rssi_worst_pct if slot["worst"] is None else min(slot["worst"], rollup.rssi_worst_pct)
            )
        if rollup.latency_p50_ms is not None and rollup.polls > 0:
            slot["p50"] += rollup.latency_p50_ms * rollup.polls
            slot["p95"] += (rollup.latency_p95_ms or 0.0) * rollup.polls
            slot["w"] += rollup.polls

    rows = [
        MeshTrendNodeRow(
            node_id=node_id,
            range_polls=slot["polls"],
            range_success_pct=_pct(slot["responses"], slot["polls"]),
            rssi_avg_pct=round(slot["rssi_sum"] / slot["rssi_n"]) if slot["rssi_n"] else None,
            rssi_worst_pct=slot["worst"],
            latency_p50_ms=round(slot["p50"] / slot["w"], 1) if slot["w"] else None,
            latency_p95_ms=round(slot["p95"] / slot["w"], 1) if slot["w"] else None,
        )
        for node_id, slot in per_node.items()
    ]
    # None sorts last: "never polled" is not "worst".
    rows.sort(key=lambda r: (r.range_success_pct is None, r.range_success_pct or 0.0, r.node_id))
    return rows


def build_fine_node_rows(windows: Iterable[Any], uri_to_id: Mapping[str, str]) -> list[MeshTrendNodeRow]:
    """The same rows from the in-memory windows, for the 3 h range.

    ``uri_to_id`` maps a node URI to its node id, because the stats windows
    are keyed by URI and every surface a person reads is keyed by node. A
    URI with no mapping keeps the URI: an unmapped node is still a node, and
    dropping it would silently shorten the list.
    """
    per_node: dict[str, dict[str, Any]] = {}
    for window in windows:
        for uri, stats in window.nodes.items():
            requests = stats.get("requests") or 0
            if requests <= 0:
                continue
            slot = per_node.setdefault(
                uri_to_id.get(uri, uri),
                {"polls": 0, "responses": 0.0, "p50": 0.0, "p95": 0.0, "w": 0},
            )
            slot["polls"] += requests
            rate = stats.get("success_rate")
            if rate is not None:
                slot["responses"] += requests * rate / 100
            latency = stats.get("poll_latency_ms")
            if latency:
                slot["p50"] += latency.get("p50", 0.0) * requests
                slot["p95"] += latency.get("p95", 0.0) * requests
                slot["w"] += requests

    rows = [
        MeshTrendNodeRow(
            node_id=node_id,
            range_polls=slot["polls"],
            range_success_pct=_pct(round(slot["responses"]), slot["polls"]),
            latency_p50_ms=round(slot["p50"] / slot["w"], 1) if slot["w"] else None,
            latency_p95_ms=round(slot["p95"] / slot["w"], 1) if slot["w"] else None,
        )
        for node_id, slot in per_node.items()
    ]
    rows.sort(key=lambda r: (r.range_success_pct is None, r.range_success_pct or 0.0, r.node_id))
    return rows


def detect_gaps(points: list[MeshTrendPoint], *, bin_seconds: int) -> list[MeshTrendGap]:
    """Stretches between points where nothing was recorded.

    Nothing records a restart, and nothing needs to: a missing stretch between
    two present ones *is* the gap. Deriving it this way also covers outages that
    were not restarts — a wedged poller, a dead border router — which a
    restart-marker column would have quietly drawn straight through.
    """
    threshold = timedelta(seconds=bin_seconds * GAP_BIN_FACTOR)
    gaps = []
    for earlier, later in pairwise(points):
        if later.ts - earlier.ts > threshold:
            gaps.append(MeshTrendGap(start=earlier.ts, end=later.ts))
    return gaps


def resolve_range(range_key: str | None) -> tuple[str, RangeSpec]:
    """The requested range, or the default. Never raises on a bad key.

    An unknown range is a page bug or a stale bookmark, and answering the
    default with a stated resolution is more useful to whoever is standing in
    a field than a 422 they cannot act on.
    """
    key = range_key if range_key in RANGE_SPECS else DEFAULT_RANGE
    return key, RANGE_SPECS[key]


def build_mesh_trends(
    range_key: str | None,
    *,
    now: datetime,
    cycles: Iterable[Mapping[str, Any]] = (),
    windows: Iterable[Any] = (),
    open_window: Any = None,
    rollups: Iterable[MeshRollup] = (),
    uri_to_id: Mapping[str, str] | None = None,
) -> MeshTrends:
    """Assemble one range's series from whichever layer can answer it.

    The caller fetches; this decides. Keeping the decision here means the
    resolution the response *claims* and the builder that actually ran can
    never disagree — which they would the moment a route grew a second way to
    choose a layer.
    """
    key, spec = resolve_range(range_key)
    since = now - spec.span

    if spec.source == "fine":
        closed = list(windows)
        points = build_fine_points(cycles, closed, since=since, bin_seconds=spec.bin_seconds)
        # The in-flight window joins the *rows* but not the points: the points
        # already carry live data from the per-cycle ring, and folding a partial
        # window into the newest bin would mix a few seconds of latency samples
        # with a full minute of them at equal weight.
        nodes = build_fine_node_rows(
            [*closed, open_window] if open_window is not None else closed,
            uri_to_id or {},
        )
    else:
        in_range = [r for r in rollups if _aware(r.bucket_start) >= since]
        points = build_rollup_points(in_range)
        nodes = build_rollup_node_rows(in_range)

    return MeshTrends(
        range_key=key,
        resolution=spec.source,
        resolution_note=spec.note,
        since=since,
        points=points,
        nodes=nodes,
        gaps=detect_gaps(points, bin_seconds=spec.bin_seconds),
    )


def _aware(ts: datetime) -> datetime:
    """Storage is naive-UTC; comparisons here are aware."""
    return ts if ts.tzinfo is not None else ts.replace(tzinfo=UTC)
