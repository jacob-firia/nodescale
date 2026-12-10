# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Turning one emitted window into the rows that survive a restart.

The rollups are built from the *same* snapshot the cloud emitter publishes.
This file is what keeps that true: if the conversion ever starts
recomputing rather than carrying, the local charts and the cloud channel can
drift apart by a percentage point and nobody can say which is right.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from src.infrastructure.tasks.mesh_telemetry import build_mesh_rollups

pytestmark = pytest.mark.unit


def _snapshot(*nodes: dict[str, Any], window_seconds: float | None = 600.0) -> dict:
    return {"window_seconds": window_seconds, "nodes": list(nodes)}


def _node(node_id: str = "N-1", **overrides: Any) -> dict[str, Any]:
    return {
        "node_id": node_id,
        "mac": "aa",
        "mesh": "subghz",
        "status": "online",
        "polls": 40,
        "responses": 39,
        "success_pct": 97.5,
        "rssi_dbm": -70,
        "latency_p50_ms": 120.0,
        "latency_p95_ms": 340.0,
        **overrides,
    }


class TestCarryingTheNumbers:
    def test_it_carries_the_window_the_emitter_measured(self) -> None:
        rollups = build_mesh_rollups(_snapshot(_node()), {})

        assert len(rollups) == 1
        assert (rollups[0].polls, rollups[0].responses) == (40, 39)

    def test_it_carries_success_rather_than_recomputing_it(self) -> None:
        """Recomputing is how the two sinks would come to disagree. If the
        emitter ever changes how success is derived, this must follow it."""
        rollups = build_mesh_rollups(_snapshot(_node(success_pct=12.5)), {})

        assert rollups[0].success_pct == 12.5

    def test_it_carries_a_null_success_as_null(self) -> None:
        rollups = build_mesh_rollups(_snapshot(_node(polls=0, responses=0, success_pct=None)), {})

        assert rollups[0].success_pct is None

    def test_it_carries_latency(self) -> None:
        rollups = build_mesh_rollups(_snapshot(_node()), {})

        assert (rollups[0].latency_p50_ms, rollups[0].latency_p95_ms) == (120.0, 340.0)

    def test_one_row_per_node(self) -> None:
        rollups = build_mesh_rollups(_snapshot(_node("N-1"), _node("N-2"), _node("N-3")), {})

        assert {r.node_id for r in rollups} == {"N-1", "N-2", "N-3"}

    def test_it_carries_each_nodes_mesh(self) -> None:
        rollups = build_mesh_rollups(_snapshot(_node("N-1"), _node("TH-1", mesh="2p4ghz")), {})

        assert {r.node_id: r.mesh for r in rollups} == {"N-1": "subghz", "TH-1": "2p4ghz"}


class TestTheRssiJoin:
    def test_it_attaches_the_accumulator_samples(self) -> None:
        rollups = build_mesh_rollups(_snapshot(_node("N-1")), {"N-1": (72, 65, 10)})

        assert (rollups[0].rssi_avg_pct, rollups[0].rssi_worst_pct, rollups[0].rssi_samples) == (72, 65, 10)

    def test_a_node_with_no_samples_still_gets_a_row(self) -> None:
        """Its poll counts are the point; the RSSI columns are honestly null."""
        rollups = build_mesh_rollups(_snapshot(_node("N-1")), {})

        assert len(rollups) == 1
        assert rollups[0].rssi_avg_pct is None
        assert rollups[0].rssi_samples == 0

    def test_samples_go_to_the_node_they_belong_to(self) -> None:
        rollups = build_mesh_rollups(
            _snapshot(_node("N-1"), _node("N-2")),
            {"N-2": (50, 40, 9)},
        )

        by_id = {r.node_id: r for r in rollups}
        assert by_id["N-1"].rssi_avg_pct is None
        assert by_id["N-2"].rssi_avg_pct == 50


class TestTheStoredBounds:
    def test_the_span_comes_from_what_the_builder_measured(self) -> None:
        """Not the nominal interval: a tick delayed by a slow poll cycle covers
        more than ten minutes, and the bounds have to say so or the gap
        detection downstream reads the overrun as missing data."""
        rollups = build_mesh_rollups(_snapshot(_node(), window_seconds=900.0), {})

        span = rollups[0].bucket_end - rollups[0].bucket_start
        assert span == timedelta(seconds=900)

    def test_every_row_in_a_window_shares_its_bounds(self) -> None:
        """So a chart can plot all nodes against the same x-axis ticks."""
        rollups = build_mesh_rollups(_snapshot(_node("N-1"), _node("N-2")), {})

        assert len({(r.bucket_start, r.bucket_end) for r in rollups}) == 1

    def test_a_window_with_no_measured_span_is_a_point(self) -> None:
        rollups = build_mesh_rollups(_snapshot(_node(), window_seconds=None), {})

        assert rollups[0].bucket_start == rollups[0].bucket_end


class TestNothingToStore:
    def test_no_snapshot_stores_nothing(self) -> None:
        """The first tick after a restart has no closed window."""
        assert build_mesh_rollups(None, {}) == []

    def test_an_empty_snapshot_stores_nothing(self) -> None:
        assert build_mesh_rollups({}, {}) == []

    def test_a_snapshot_with_no_nodes_stores_nothing(self) -> None:
        assert build_mesh_rollups(_snapshot(), {}) == []

    def test_a_node_with_no_identity_is_skipped(self) -> None:
        """A row keyed on nothing cannot be read back or charted."""
        assert build_mesh_rollups(_snapshot(_node(node_id="")), {}) == []
