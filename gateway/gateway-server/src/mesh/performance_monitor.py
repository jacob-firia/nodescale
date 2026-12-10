# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Performance metrics monitor for mesh network optimization.

Aggregates performance statistics over rolling time windows:
- Latency histograms (P50, P95, P99, max)
- Payload size distributions
- Poll success rates
- Command acknowledgment timing
- Network utilization

Storage: ``RingBuffer[StatsWindow]`` for completed windows. NodeMetrics
keeps its own raw deques for sliding-sample percentile math because
those samples never leave NodeMetrics — they're aggregated into a
StatsWindow on every ``write_stats`` call.
"""

import logging
import time
from collections import defaultdict, deque
from datetime import UTC, datetime
from typing import Any, Optional

from src.core.shared.pagination import paginate_in_memory
from src.core.shared.ring_buffer import RingBuffer
from src.mesh.stats_window import StatsWindow

log = logging.getLogger(__name__)


class PerformanceMonitor:
    """Tracks and aggregates mesh network performance metrics."""

    # Compatibility flag: decorators check getattr(monitor, "enabled", False)
    enabled = True

    def __init__(
        self,
        maxlen: int = 1000,
        window_seconds: int = 60,
    ):
        """Initialize performance monitor.

        Args:
            maxlen: Maximum number of completed stats windows to retain
            window_seconds: Aggregation window size (default: 60s)
        """
        self.window_seconds = window_seconds
        self._stats_buffer: RingBuffer[StatsWindow] = RingBuffer(maxlen)

        # Per-node metrics storage
        self.node_metrics: dict[str, NodeMetrics] = defaultdict(lambda: NodeMetrics(window_seconds))

        # Global network metrics
        self.total_requests = 0
        self.total_bytes_sent = 0
        self.total_bytes_received = 0
        self.window_start_time = time.time()

    def record_poll(
        self,
        node_uri: str,
        success: bool,  # noqa: FBT001
        latency_ms: Optional[float] = None,
        request_size: Optional[int] = None,
        response_size: Optional[int] = None,
    ) -> None:
        """Record a node poll attempt.

        Args:
            node_uri: Node URI
            success: Whether poll succeeded
            latency_ms: Request latency (if successful)
            request_size: Request payload size in bytes
            response_size: Response payload size in bytes
        """
        metrics = self.node_metrics[node_uri]
        metrics.record_poll(success, latency_ms, request_size, response_size)

        # Update global counters
        self.total_requests += 1
        if request_size:
            self.total_bytes_sent += request_size
        if response_size:
            self.total_bytes_received += response_size

    def record_command(self, node_uri: str, queue_to_ack_ms: float) -> None:
        """Record command lifecycle timing.

        Args:
            node_uri: Node URI
            queue_to_ack_ms: Time from command queue to acknowledgment
        """
        metrics = self.node_metrics[node_uri]
        metrics.record_command(queue_to_ack_ms)

    def should_write_stats(self) -> bool:
        """Check if it's time to write aggregated stats.

        Returns:
            True if window has elapsed
        """
        elapsed = time.time() - self.window_start_time
        return elapsed >= self.window_seconds

    def write_stats(self) -> None:
        """Write aggregated statistics to the ring buffer and reset window."""
        elapsed = time.time() - self.window_start_time
        # Guard against time.time() returning the same float twice in
        # very tight back-to-back calls — without this, the per-second
        # rate calculations below raise ZeroDivisionError. A clamp to a
        # 1 ms floor produces the same numerical result the original
        # code would have produced on a slightly less precise clock.
        rate_divisor = elapsed if elapsed > 0 else 1e-3

        # Per-node statistics: only include nodes that polled this window.
        nodes: dict[str, dict[str, Any]] = {}
        for node_uri, metrics in self.node_metrics.items():
            node_stats = metrics.get_stats()
            if node_stats.get("requests", 0) > 0:
                nodes[node_uri] = node_stats

        window = StatsWindow(
            timestamp=datetime.now(UTC),
            window_seconds=round(elapsed, 1),
            nodes=nodes,
            totals={
                "requests_per_sec": round(self.total_requests / rate_divisor, 2),
                "bytes_sent_per_sec": round(self.total_bytes_sent / rate_divisor, 0),
                "bytes_received_per_sec": round(self.total_bytes_received / rate_divisor, 0),
            },
        )

        self._stats_buffer.append(window)
        self.reset_window()

    def reset_window(self) -> None:
        """Reset metrics window for next aggregation period."""
        self.window_start_time = time.time()
        self.total_requests = 0
        self.total_bytes_sent = 0
        self.total_bytes_received = 0

        # Reset per-node metrics
        for metrics in self.node_metrics.values():
            metrics.reset()

    def windows_since(self, since: Optional[datetime]) -> list[StatsWindow]:
        """Completed windows stamped strictly after ``since`` (all when None).

        The per-node numbers a caller wants for a span longer than one window
        only exist here: ``node_metrics`` is wiped by ``reset_window`` on every
        flush, so reading it live gives the last ``window_seconds`` and nothing
        more. A ten-minute consumer that reads ``node_metrics`` directly gets a
        one-minute sample wearing a ten-minute label.

        Typed windows rather than ``get_entries``' wire dicts: callers doing
        arithmetic want the datetime, not an ISO string to re-parse.
        """
        windows = self._stats_buffer.get_all()
        if since is None:
            return list(windows)
        return [w for w in windows if w.timestamp > since]

    def open_window(self) -> Optional[StatsWindow]:
        """The window still being filled, or None if nothing has polled in it.

        ``_stats_buffer`` only gains a window when one *closes*, so for the
        first ``window_seconds`` after a start — and for the newest minute at
        any moment after that — the completed windows say nothing about what is
        happening right now. A per-node table that goes blank for a minute
        after every restart is worst exactly when somebody restarted the
        gateway to fix something and is watching to see whether it worked.

        Not appended to the ring: this window is not finished, and writing it
        would double-count it against the real one when it closes.
        """
        nodes = {uri: stats for uri, m in self.node_metrics.items() if (stats := m.get_stats())["requests"] > 0}
        if not nodes:
            return None
        return StatsWindow(
            timestamp=datetime.now(UTC),
            window_seconds=round(time.time() - self.window_start_time, 1),
            nodes=nodes,
            totals={},
        )

    def get_entries(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
        order: str = "desc",
    ) -> tuple[list[dict[str, Any]], int, bool]:
        """Query the in-memory stats buffer with pagination.

        Returns:
            Tuple of ``(entries, total_count, has_more)`` where ``entries``
            are dict-shaped wire payloads serialised from typed
            ``StatsWindow`` instances.
        """
        windows = self._stats_buffer.get_all()
        dicts = [w.to_dict() for w in windows]
        return paginate_in_memory(
            dicts,
            limit=limit,
            offset=offset,
            order=order,
            sort_key=lambda d: d.get("timestamp", ""),
        )


class NodeMetrics:
    """Tracks metrics for a single node."""

    def __init__(self, window_seconds: int):
        """Initialize node metrics.

        Args:
            window_seconds: Rolling window size for metrics
        """
        self.window_seconds = window_seconds

        # Poll tracking
        self.polls = 0
        self.successes = 0
        self.timeouts = 0

        # Latency tracking (milliseconds)
        self.latencies: deque[Any] = deque[Any](maxlen=1000)  # Keep last 1000 samples

        # Payload size tracking (bytes)
        self.request_sizes: deque[Any] = deque[Any](maxlen=1000)
        self.response_sizes: deque[Any] = deque[Any](maxlen=1000)

        # Command tracking
        self.commands_sent = 0
        self.commands_acked = 0
        self.command_latencies: deque[Any] = deque[Any](maxlen=100)

    def record_poll(
        self,
        success: bool,  # noqa: FBT001
        latency_ms: Optional[float],
        request_size: Optional[int],
        response_size: Optional[int],
    ) -> None:
        """Record poll attempt."""
        self.polls += 1

        if success:
            self.successes += 1
            if latency_ms is not None:
                self.latencies.append(latency_ms)
        else:
            self.timeouts += 1

        if request_size is not None:
            self.request_sizes.append(request_size)
        if response_size is not None:
            self.response_sizes.append(response_size)

    def record_command(self, queue_to_ack_ms: float) -> None:
        """Record command lifecycle."""
        self.commands_sent += 1
        self.commands_acked += 1
        self.command_latencies.append(queue_to_ack_ms)

    def get_stats(self) -> dict[str, Any]:
        """Compute aggregated statistics.

        Returns field names matching the frontend ``NodeStats`` contract:
        ``requests``, ``bytes_sent``, ``bytes_received``, ``success_rate``,
        ``poll_latency_ms`` (with avg/min/p50/p95/p99/max),
        ``cmd_latency_ms`` (with avg/min/p50/p95/max).
        """
        stats: dict[str, Any] = {
            "requests": self.polls,
            "bytes_sent": sum(self.request_sizes) if self.request_sizes else 0,
            "bytes_received": sum(self.response_sizes) if self.response_sizes else 0,
            "success_rate": round(self.successes / self.polls * 100, 1) if self.polls > 0 else None,
        }

        if self.latencies:
            sorted_lat = sorted(self.latencies)
            stats["poll_latency_ms"] = {
                "avg": round(sum(sorted_lat) / len(sorted_lat), 1),
                "min": round(min(sorted_lat), 1),
                "p50": round(self._percentile(sorted_lat, 50), 1),
                "p95": round(self._percentile(sorted_lat, 95), 1),
                "p99": round(self._percentile(sorted_lat, 99), 1),
                "max": round(max(sorted_lat), 1),
            }

        if self.commands_sent > 0:
            stats["commands_sent"] = self.commands_sent
            stats["commands_acked"] = self.commands_acked

            if self.command_latencies:
                sorted_cmd = sorted(self.command_latencies)
                stats["cmd_latency_ms"] = {
                    "avg": round(sum(sorted_cmd) / len(sorted_cmd), 1),
                    "min": round(min(sorted_cmd), 1),
                    "p50": round(self._percentile(sorted_cmd, 50), 1),
                    "p95": round(self._percentile(sorted_cmd, 95), 1),
                    "max": round(max(sorted_cmd), 1),
                }

        return stats

    def reset(self) -> None:
        """Reset metrics for next window."""
        self.polls = 0
        self.successes = 0
        self.timeouts = 0
        self.latencies.clear()
        self.request_sizes.clear()
        self.response_sizes.clear()
        self.commands_sent = 0
        self.commands_acked = 0
        self.command_latencies.clear()

    @staticmethod
    def _percentile(sorted_data: list[float], percentile: int) -> float:
        """Calculate percentile from sorted data.

        Args:
            sorted_data: Pre-sorted list of values
            percentile: Percentile to compute (0-100)

        Returns:
            Percentile value
        """
        if not sorted_data:
            return 0.0

        n = len(sorted_data)
        index = (percentile / 100.0) * (n - 1)

        if index.is_integer():
            return sorted_data[int(index)]
        lower = int(index)
        upper = lower + 1
        weight = index - lower
        return sorted_data[lower] * (1 - weight) + sorted_data[upper] * weight
