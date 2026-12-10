# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for StatsWindow dataclass."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.mesh.stats_window import StatsWindow

pytestmark = pytest.mark.unit


@pytest.fixture
def fixed_ts() -> datetime:
    return datetime(2026, 5, 8, 12, 34, 56, tzinfo=UTC)


class TestStatsWindow:
    def test_to_dict_round_trip(self, fixed_ts: datetime) -> None:
        window = StatsWindow(
            timestamp=fixed_ts,
            window_seconds=60.0,
            nodes={"u1": {"requests": 10, "success_rate": 90.0}},
            totals={"requests_per_sec": 0.16, "bytes_sent_per_sec": 1024.0},
        )
        d = window.to_dict()
        assert d == {
            "timestamp": "2026-05-08T12:34:56+00:00",
            "window_seconds": 60.0,
            "nodes": {"u1": {"requests": 10, "success_rate": 90.0}},
            "totals": {"requests_per_sec": 0.16, "bytes_sent_per_sec": 1024.0},
        }

    def test_empty_nodes_and_totals(self, fixed_ts: datetime) -> None:
        window = StatsWindow(
            timestamp=fixed_ts,
            window_seconds=60.0,
            nodes={},
            totals={},
        )
        d = window.to_dict()
        assert d["nodes"] == {}
        assert d["totals"] == {}

    def test_is_frozen(self, fixed_ts: datetime) -> None:
        window = StatsWindow(
            timestamp=fixed_ts,
            window_seconds=60.0,
            nodes={},
            totals={},
        )
        with pytest.raises((AttributeError, TypeError)):
            window.window_seconds = 30.0  # type: ignore[misc]
