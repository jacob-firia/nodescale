# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Characterization tests for PerformanceMonitor.

Locks in the current behavior of write_stats / get_entries / _stats_buffer
before the RingBuffer refactor. NodeMetrics percentile math is left out of
scope because that subsystem is intentionally not being refactored.
"""

from __future__ import annotations

import time

import pytest

from src.mesh.performance_monitor import PerformanceMonitor

pytestmark = pytest.mark.unit


class TestEnabledFlag:
    def test_enabled_class_attribute_default_true(self) -> None:
        # Decorators do `getattr(monitor, "enabled", False)`.
        assert PerformanceMonitor.enabled is True
        monitor = PerformanceMonitor()
        assert monitor.enabled is True


class TestWriteStats:
    def test_write_stats_appends_one_window(self) -> None:
        monitor = PerformanceMonitor(maxlen=10, window_seconds=1)
        monitor.record_poll(
            node_uri="coap://[fe80::1]/",
            success=True,
            latency_ms=12.5,
            request_size=10,
            response_size=20,
        )
        monitor.write_stats()
        entries, total, _ = monitor.get_entries()
        assert total == 1
        window = entries[0]
        assert "timestamp" in window
        assert "window_seconds" in window
        assert "nodes" in window
        assert "totals" in window

    def test_totals_contains_rate_keys(self) -> None:
        monitor = PerformanceMonitor(maxlen=10, window_seconds=1)
        monitor.record_poll(
            node_uri="u1",
            success=True,
            latency_ms=1.0,
            request_size=100,
            response_size=200,
        )
        time.sleep(0.05)  # ensure non-zero elapsed
        monitor.write_stats()
        window = monitor.get_entries()[0][0]
        assert "requests_per_sec" in window["totals"]
        assert "bytes_sent_per_sec" in window["totals"]
        assert "bytes_received_per_sec" in window["totals"]
        assert window["totals"]["requests_per_sec"] >= 0

    def test_per_node_stats_populate_when_polls_recorded(self) -> None:
        # The per-node filter keys on "requests", which NodeMetrics.get_stats
        # reports; keyed on anything else, the nodes dict would stay silently
        # empty. Active nodes appear.
        monitor = PerformanceMonitor(maxlen=10, window_seconds=1)
        monitor.record_poll(
            node_uri="coap://[fe80::1]/",
            success=True,
            latency_ms=12.5,
            request_size=10,
            response_size=20,
        )
        monitor.write_stats()
        window = monitor.get_entries()[0][0]
        assert "coap://[fe80::1]/" in window["nodes"]
        node_stats = window["nodes"]["coap://[fe80::1]/"]
        assert node_stats["requests"] == 1
        assert node_stats["success_rate"] == 100.0

    def test_idle_nodes_are_excluded(self) -> None:
        # Nodes that have not polled this window must not appear in the
        # nodes dict. write_stats with no record_poll → nodes is empty.
        monitor = PerformanceMonitor(maxlen=10, window_seconds=1)
        time.sleep(0.001)
        monitor.write_stats()
        window = monitor.get_entries()[0][0]
        assert window["nodes"] == {}

    def test_zero_elapsed_does_not_raise(self) -> None:
        # write_stats called twice in a tight loop can see time.time()
        # return the same float twice; elapsed == 0 is clamped to a 1 ms
        # floor rather than dividing by zero.
        monitor = PerformanceMonitor(maxlen=10, window_seconds=0)
        monitor.record_poll(
            node_uri="u1",
            success=True,
            latency_ms=1.0,
            request_size=1,
            response_size=1,
        )
        # No sleep — simulate same-tick back-to-back writes.
        monitor.write_stats()
        monitor.write_stats()
        _, total, _ = monitor.get_entries()
        assert total == 2


class TestShouldWriteStats:
    def test_returns_false_immediately_after_init(self) -> None:
        monitor = PerformanceMonitor(maxlen=10, window_seconds=60)
        assert monitor.should_write_stats() is False

    def test_returns_true_after_window_elapsed(self) -> None:
        monitor = PerformanceMonitor(maxlen=10, window_seconds=0)
        # window_seconds=0 means any elapsed >= 0 returns True.
        assert monitor.should_write_stats() is True


class TestGetEntries:
    def test_empty_buffer_returns_empty(self) -> None:
        monitor = PerformanceMonitor(maxlen=10)
        entries, total, has_more = monitor.get_entries()
        assert entries == []
        assert total == 0
        assert has_more is False

    def test_pagination_limit_offset_has_more(self) -> None:
        monitor = PerformanceMonitor(maxlen=10, window_seconds=0)
        for _ in range(5):
            monitor.record_poll(
                node_uri="u1",
                success=True,
                latency_ms=1.0,
                request_size=1,
                response_size=1,
            )
            # Dodge a pre-existing ZeroDivisionError in write_stats when
            # time.time() returns the same float twice in a tight loop.
            time.sleep(0.001)
            monitor.write_stats()
        entries, total, has_more = monitor.get_entries(limit=2, offset=0)
        assert total == 5
        assert len(entries) == 2
        assert has_more is True

    def test_default_order_is_desc_by_timestamp(self) -> None:
        monitor = PerformanceMonitor(maxlen=10, window_seconds=0)
        for _ in range(3):
            monitor.record_poll(
                node_uri="u1",
                success=True,
                latency_ms=1.0,
                request_size=1,
                response_size=1,
            )
            monitor.write_stats()
            time.sleep(0.005)
        entries, total, _ = monitor.get_entries()
        assert total == 3
        # All timestamps must be parseable ISO 8601 with TZ.
        from datetime import datetime as _dt
        from itertools import pairwise

        parsed = [_dt.fromisoformat(e["timestamp"]) for e in entries]
        assert all(p.tzinfo is not None for p in parsed)
        # Newest-first: monotonically non-increasing, and at least the
        # first vs. last differ (with sleep(0.005) between writes).
        for a, b in pairwise(parsed):
            assert a >= b
        assert parsed[0] > parsed[-1]

    def test_capacity_eviction(self) -> None:
        monitor = PerformanceMonitor(maxlen=2, window_seconds=0)
        for _ in range(4):
            monitor.record_poll(
                node_uri="u1",
                success=True,
                latency_ms=1.0,
                request_size=1,
                response_size=1,
            )
            # Dodge a pre-existing ZeroDivisionError in write_stats when
            # time.time() returns the same float twice in a tight loop.
            time.sleep(0.001)
            monitor.write_stats()
        _, total, _ = monitor.get_entries()
        assert total == 2  # oldest two evicted


class TestWindowsSince:
    """The per-node history accessor the mesh_node emitter reads.

    node_metrics is wiped by reset_window on every flush, so anything wanting
    more than one window's worth of per-node numbers has to come here.
    """

    @staticmethod
    def _write_window(monitor: PerformanceMonitor, uri: str) -> None:
        monitor.record_poll(node_uri=uri, success=True, latency_ms=5.0, request_size=1, response_size=1)
        time.sleep(0.001)  # same clock guard the eviction test uses
        monitor.write_stats()

    def test_none_returns_every_completed_window(self) -> None:
        monitor = PerformanceMonitor(window_seconds=0)
        for _ in range(3):
            self._write_window(monitor, "u1")

        assert len(monitor.windows_since(None)) == 3

    def test_it_returns_only_windows_after_the_mark(self) -> None:
        monitor = PerformanceMonitor(window_seconds=0)
        self._write_window(monitor, "u1")
        mark = monitor.windows_since(None)[-1].timestamp
        self._write_window(monitor, "u1")
        self._write_window(monitor, "u1")

        assert len(monitor.windows_since(mark)) == 2

    def test_the_mark_itself_is_excluded(self) -> None:
        """Strictly after, so a window is never counted into two buckets."""
        monitor = PerformanceMonitor(window_seconds=0)
        self._write_window(monitor, "u1")
        only = monitor.windows_since(None)[0]

        assert monitor.windows_since(only.timestamp) == []

    def test_windows_carry_per_node_stats(self) -> None:
        monitor = PerformanceMonitor(window_seconds=0)
        self._write_window(monitor, "u1")

        window = monitor.windows_since(None)[0]
        assert "u1" in window.nodes
        assert window.nodes["u1"]["requests"] == 1

    def test_an_untouched_monitor_has_no_windows(self) -> None:
        assert PerformanceMonitor().windows_since(None) == []


class TestOpenWindow:
    """The window still filling.

    _stats_buffer only gains a window when one closes, so for the first
    window_seconds after a start the completed windows say nothing about what
    is happening right now. A per-node table blank for a minute after every
    restart is worst exactly when somebody restarted to fix something.
    """

    def test_an_untouched_monitor_has_no_open_window(self) -> None:
        assert PerformanceMonitor().open_window() is None

    def test_polling_opens_one_before_any_window_closes(self) -> None:
        monitor = PerformanceMonitor(window_seconds=3600)  # nothing will close
        monitor.record_poll(node_uri="u1", success=True, latency_ms=5.0, request_size=1, response_size=1)

        window = monitor.open_window()

        assert window is not None
        assert window.nodes["u1"]["requests"] == 1

    def test_it_is_not_appended_to_the_ring(self) -> None:
        """It is not finished; writing it would double-count it on close."""
        monitor = PerformanceMonitor(window_seconds=3600)
        monitor.record_poll(node_uri="u1", success=True, latency_ms=5.0, request_size=1, response_size=1)

        monitor.open_window()

        assert monitor.windows_since(None) == []

    def test_a_node_with_no_polls_this_window_is_absent(self) -> None:
        monitor = PerformanceMonitor(window_seconds=3600)
        monitor.record_poll(node_uri="u1", success=True, latency_ms=5.0, request_size=1, response_size=1)
        monitor.reset_window()

        assert monitor.open_window() is None
