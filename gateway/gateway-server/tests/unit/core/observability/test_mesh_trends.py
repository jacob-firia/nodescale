# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The mesh trend series, at both resolutions.

Everything in this file is counting, and counting can be wrong in a way that
looks healthy — a `success_rate` derived from "the call did not raise" rather
than from what the nodes returned sits at 100% through outages.

So the cases pinned here are mostly the ones where a plausible implementation
gives a plausible wrong answer: averaging percentages instead of re-deriving
from counts, treating "not polled" as 0%, drawing a line across a gap, and
claiming per-poll resolution over a range that only ever stored ten-minute
averages.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from src.core.observability.mesh_rollup import MeshRollup
from src.core.observability.use_cases.mesh_trends import (
    DEFAULT_RANGE,
    RANGE_SPECS,
    build_fine_node_rows,
    build_fine_points,
    build_mesh_trends,
    build_rollup_node_rows,
    build_rollup_points,
    detect_gaps,
    resolve_range,
)

pytestmark = pytest.mark.unit

NOON = datetime(2026, 8, 14, 12, 0, tzinfo=UTC)
NOON_EPOCH = NOON.timestamp()


def _cycle(offset_s: float, *, polled: int = 10, successes: int = 10) -> dict[str, Any]:
    return {
        "ts": NOON_EPOCH + offset_s,
        "polled": polled,
        "successes": successes,
        "timeouts": polled - successes,
        "suppressed": 0,
    }


def _window(offset_s: float, nodes: dict[str, dict[str, Any]]) -> SimpleNamespace:
    return SimpleNamespace(timestamp=NOON + timedelta(seconds=offset_s), nodes=nodes)


def _node_stats(*, requests: int = 10, success_rate: float | None = 100.0, p50: float = 100.0, p95: float = 200.0):
    return {
        "requests": requests,
        "success_rate": success_rate,
        "poll_latency_ms": {"p50": p50, "p95": p95},
    }


def _rollup(
    node_id: str = "N-1",
    *,
    bucket: datetime = NOON,
    polls: int = 40,
    responses: int = 40,
    p50: float | None = 100.0,
    p95: float | None = 200.0,
    rssi: tuple[int | None, int | None, int] = (70, 60, 10),
) -> MeshRollup:
    avg, worst, samples = rssi
    return MeshRollup(
        node_id=node_id,
        mesh="subghz",
        bucket_start=bucket,
        bucket_end=bucket + timedelta(minutes=10),
        polls=polls,
        responses=responses,
        success_pct=(round(responses / polls * 100, 1) if polls else None),
        rssi_avg_pct=avg,
        rssi_worst_pct=worst,
        rssi_samples=samples,
        latency_p50_ms=p50,
        latency_p95_ms=p95,
    )


class TestTheFineSeries:
    def test_success_comes_from_what_the_nodes_returned(self) -> None:
        """Success is what the nodes returned, not the absence of an exception:
        derived from no exception, it would read 100% through a total outage."""
        points = build_fine_points(
            [_cycle(0, polled=10, successes=4), _cycle(6, polled=10, successes=6)],
            [],
            since=NOON - timedelta(minutes=1),
        )

        assert len(points) == 1
        assert points[0].success_pct == 50.0  # 10 of 20, not the mean of 40 and 60

    def test_a_total_outage_reads_as_zero_not_blank(self) -> None:
        points = build_fine_points([_cycle(0, polled=8, successes=0)], [], since=NOON - timedelta(minutes=1))

        assert points[0].success_pct == 0.0

    def test_a_bin_with_no_polls_has_no_success_number(self) -> None:
        """Nothing was measured. Zero would claim an outage that did not happen."""
        points = build_fine_points([_cycle(0, polled=0, successes=0)], [], since=NOON - timedelta(minutes=1))

        assert points[0].success_pct is None

    def test_it_bins_cycles_by_the_minute(self) -> None:
        cycles = [_cycle(offset) for offset in (0, 6, 12, 61, 67)]

        points = build_fine_points(cycles, [], since=NOON - timedelta(minutes=1))

        assert len(points) == 2

    def test_cycle_time_is_the_gap_between_cycles(self) -> None:
        """The gateway stores a timestamp per cycle, not a duration; the series
        the mock charts is the successive delta."""
        points = build_fine_points([_cycle(0), _cycle(6), _cycle(12)], [], since=NOON - timedelta(minutes=1))

        assert points[0].cycle_seconds == 6.0

    def test_latency_comes_from_the_stats_windows(self) -> None:
        points = build_fine_points(
            [_cycle(0)],
            [_window(0, {"u1": _node_stats(requests=10, p50=150.0, p95=400.0)})],
            since=NOON - timedelta(minutes=1),
        )

        assert points[0].latency_p50_ms == 150.0
        assert points[0].latency_p95_ms == 400.0

    def test_latency_is_weighted_by_polls(self) -> None:
        """A node polled twice must not count as much as one polled forty times."""
        points = build_fine_points(
            [_cycle(0)],
            [
                _window(
                    0,
                    {
                        "u1": _node_stats(requests=40, p50=100.0),
                        "u2": _node_stats(requests=10, p50=600.0),
                    },
                )
            ],
            since=NOON - timedelta(minutes=1),
        )

        assert points[0].latency_p50_ms == 200.0  # not the flat mean of 350

    def test_it_excludes_data_before_the_range(self) -> None:
        points = build_fine_points(
            [_cycle(-7200), _cycle(0)],
            [],
            since=NOON - timedelta(minutes=1),
        )

        assert len(points) == 1

    def test_no_data_is_an_empty_series_not_a_zero_line(self) -> None:
        assert build_fine_points([], [], since=NOON) == []


class TestTheRollupSeries:
    def test_it_rederives_success_from_the_counts(self) -> None:
        """Averaging the stored per-node percentages would weight a node polled
        twice the same as one polled forty times."""
        points = build_rollup_points(
            [
                _rollup("N-1", polls=40, responses=40),
                _rollup("N-2", polls=10, responses=0),
            ]
        )

        assert len(points) == 1
        assert points[0].success_pct == 80.0  # 40 of 50, not the mean of 100 and 0

    def test_one_point_per_bucket(self) -> None:
        points = build_rollup_points(
            [
                _rollup("N-1", bucket=NOON),
                _rollup("N-2", bucket=NOON),
                _rollup("N-1", bucket=NOON + timedelta(minutes=10)),
            ]
        )

        assert len(points) == 2

    def test_it_counts_the_nodes_that_answered(self) -> None:
        points = build_rollup_points(
            [
                _rollup("N-1", responses=40),
                _rollup("N-2", responses=0),
                _rollup("N-3", responses=1),
            ]
        )

        assert points[0].nodes_answering == 2

    def test_it_offers_no_cycle_time(self) -> None:
        """Cycle time is a fleet measurement and the rollups are per-node, so
        this range never stored one. A flat line would be an invention."""
        points = build_rollup_points([_rollup()])

        assert points[0].cycle_seconds is None

    def test_points_come_back_in_time_order(self) -> None:
        points = build_rollup_points(
            [
                _rollup(bucket=NOON + timedelta(minutes=20)),
                _rollup(bucket=NOON),
                _rollup(bucket=NOON + timedelta(minutes=10)),
            ]
        )

        assert [p.ts for p in points] == sorted(p.ts for p in points)


class TestTheNodeRows:
    def test_they_sum_the_range_not_one_bucket(self) -> None:
        rows = build_rollup_node_rows(
            [
                _rollup("N-1", bucket=NOON, polls=40, responses=40),
                _rollup("N-1", bucket=NOON + timedelta(minutes=10), polls=40, responses=0),
            ]
        )

        assert len(rows) == 1
        assert rows[0].range_polls == 80
        assert rows[0].range_success_pct == 50.0

    def test_the_worst_row_comes_first(self) -> None:
        """The list is read to find the problem, not to admire the healthy rows."""
        rows = build_rollup_node_rows(
            [
                _rollup("WP-good", responses=40),
                _rollup("WP-bad", responses=4),
                _rollup("WP-middling", responses=30),
            ]
        )

        assert [r.node_id for r in rows] == ["WP-bad", "WP-middling", "WP-good"]

    def test_a_node_never_polled_sorts_last_not_first(self) -> None:
        """ "Never polled" is a different question from "worst", and putting it
        at the top would bury the node that is actually failing."""
        rows = build_rollup_node_rows(
            [
                _rollup("WP-unpolled", polls=0, responses=0),
                _rollup("WP-bad", polls=40, responses=4),
            ]
        )

        assert [r.node_id for r in rows] == ["WP-bad", "WP-unpolled"]
        assert rows[-1].range_success_pct is None

    def test_worst_rssi_is_the_worst_seen_not_the_last(self) -> None:
        rows = build_rollup_node_rows(
            [
                _rollup("N-1", bucket=NOON, rssi=(70, 65, 10)),
                _rollup("N-1", bucket=NOON + timedelta(minutes=10), rssi=(68, 30, 10)),
            ]
        )

        assert rows[0].rssi_worst_pct == 30

    def test_average_rssi_is_weighted_by_samples(self) -> None:
        rows = build_rollup_node_rows(
            [
                _rollup("N-1", bucket=NOON, rssi=(80, 80, 10)),
                _rollup("N-1", bucket=NOON + timedelta(minutes=10), rssi=(40, 40, 30)),
            ]
        )

        assert rows[0].rssi_avg_pct == 50  # (80*10 + 40*30) / 40


class TestTheFineNodeRows:
    def test_it_maps_uris_to_nodes(self) -> None:
        """The windows are keyed by URI; every surface a person reads is keyed
        by node."""
        rows = build_fine_node_rows([_window(0, {"u1": _node_stats()})], {"u1": "node-1"})

        assert rows[0].node_id == "node-1"

    def test_an_unmapped_uri_keeps_its_uri(self) -> None:
        """An unmapped node is still a node; dropping it would silently shorten
        the list and hide exactly the node most likely to be misconfigured."""
        rows = build_fine_node_rows([_window(0, {"u1": _node_stats()})], {})

        assert rows[0].node_id == "u1"

    def test_it_accumulates_across_windows(self) -> None:
        rows = build_fine_node_rows(
            [
                _window(0, {"u1": _node_stats(requests=10, success_rate=100.0)}),
                _window(60, {"u1": _node_stats(requests=10, success_rate=0.0)}),
            ],
            {},
        )

        assert rows[0].range_polls == 20
        assert rows[0].range_success_pct == 50.0

    def test_a_node_with_no_requests_is_not_a_row(self) -> None:
        rows = build_fine_node_rows([_window(0, {"u1": _node_stats(requests=0)})], {})

        assert rows == []


class TestGaps:
    def test_a_missing_stretch_becomes_a_gap(self) -> None:
        """Nothing records a restart, and nothing needs to: absence is the gap.
        Deriving it this way also covers a wedged poller, which a
        restart-marker column would have drawn straight through."""
        points = build_rollup_points(
            [
                _rollup(bucket=NOON),
                _rollup(bucket=NOON + timedelta(hours=1)),
            ]
        )

        gaps = detect_gaps(points, bin_seconds=600)

        assert len(gaps) == 1
        assert gaps[0].start == points[0].ts

    def test_consecutive_buckets_are_not_a_gap(self) -> None:
        points = build_rollup_points(
            [
                _rollup(bucket=NOON),
                _rollup(bucket=NOON + timedelta(minutes=10)),
            ]
        )

        assert detect_gaps(points, bin_seconds=600) == []

    def test_one_late_tick_is_not_an_outage(self) -> None:
        """Drawing every late tick as a hole would train the reader to ignore
        the holes."""
        points = build_rollup_points(
            [
                _rollup(bucket=NOON),
                _rollup(bucket=NOON + timedelta(minutes=15)),
            ]
        )

        assert detect_gaps(points, bin_seconds=600) == []

    def test_a_single_point_has_no_gaps(self) -> None:
        assert detect_gaps(build_rollup_points([_rollup()]), bin_seconds=600) == []


class TestRangeSelection:
    @pytest.mark.parametrize("key", list(RANGE_SPECS))
    def test_every_offered_range_resolves_to_itself(self, key: str) -> None:
        assert resolve_range(key)[0] == key

    def test_an_unknown_range_falls_back_rather_than_failing(self) -> None:
        """A stale bookmark should not hand somebody in a field an error they
        cannot act on."""
        assert resolve_range("42y")[0] == DEFAULT_RANGE

    def test_no_range_is_the_default(self) -> None:
        assert resolve_range(None)[0] == DEFAULT_RANGE

    def test_the_short_range_reads_memory(self) -> None:
        assert RANGE_SPECS["3h"].source == "fine"

    @pytest.mark.parametrize("key", ["24h", "7d"])
    def test_the_long_ranges_read_storage(self, key: str) -> None:
        """The whole point of the rollup table: these survive a restart."""
        assert RANGE_SPECS[key].source == "rollup"


class TestAssembly:
    def test_the_short_range_is_served_from_memory(self) -> None:
        trends = build_mesh_trends(
            "3h",
            now=NOON,
            cycles=[_cycle(-60)],
            rollups=[_rollup(bucket=NOON - timedelta(hours=2))],
        )

        assert trends.resolution == "fine"
        assert len(trends.points) == 1  # the cycle, not the rollup

    def test_the_long_range_is_served_from_storage(self) -> None:
        trends = build_mesh_trends(
            "24h",
            now=NOON,
            cycles=[_cycle(-60)],
            rollups=[_rollup(bucket=NOON - timedelta(hours=2))],
        )

        assert trends.resolution == "rollup"
        assert len(trends.points) == 1  # the rollup, not the cycle

    def test_it_says_which_resolution_answered(self) -> None:
        """Frontend copy would drift away from the query that produced the
        numbers; this cannot."""
        assert "three hours" in build_mesh_trends("3h", now=NOON).resolution_note
        assert "Ten-minute" in build_mesh_trends("7d", now=NOON).resolution_note

    def test_it_drops_rollups_older_than_the_range(self) -> None:
        trends = build_mesh_trends(
            "24h",
            now=NOON,
            rollups=[
                _rollup(bucket=NOON - timedelta(days=3)),
                _rollup(bucket=NOON - timedelta(hours=1)),
            ],
        )

        assert len(trends.points) == 1

    def test_it_accepts_naive_stored_timestamps(self) -> None:
        """Storage is naive-UTC; the range comparison is aware."""
        trends = build_mesh_trends(
            "24h",
            now=NOON,
            rollups=[_rollup(bucket=(NOON - timedelta(hours=1)).replace(tzinfo=None))],
        )

        assert len(trends.points) == 1

    def test_it_reports_the_window_it_covered(self) -> None:
        trends = build_mesh_trends("7d", now=NOON)

        assert trends.since == NOON - timedelta(days=7)

    def test_an_empty_gateway_is_an_empty_answer_not_an_error(self) -> None:
        trends = build_mesh_trends("3h", now=NOON)

        assert trends.points == []
        assert trends.nodes == []
        assert trends.gaps == []
