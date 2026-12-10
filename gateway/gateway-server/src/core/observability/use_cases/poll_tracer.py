# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Per-poll tracing for CoAP polling diagnostics.

Captures two types of events in a ring buffer:
1. Successful polls (via mesh observer callback) — records node, timestamp, feature count
2. Failure snapshots (via periodic sampling) — detects poll count increments without
   response count increments, recording timeout/failure events

The ring buffer is queryable via the 'poll-trace' diag command.
"""

from datetime import UTC, datetime
from typing import Any, Optional

from src.core.shared.ring_buffer import RingBuffer


class PollTracer:
    """Traces CoAP poll events for diagnostic inspection."""

    def __init__(self, maxlen: int = 200) -> None:
        self._buffer: RingBuffer[dict[str, Any]] = RingBuffer(maxlen)
        self._capacity = maxlen
        self._success_count: int = 0
        self._failure_count: int = 0
        # Snapshot of per-node poll/response counts for failure detection
        self._last_snapshot: dict[str, tuple[Any, ...]] = {}  # mac -> (poll_count, response_count, failed_polls)

    def on_node_update(self, node_twin: Any, update_data: dict[str, Any]) -> None:
        """Mesh observer callback — records successful poll events."""
        if not update_data:
            return
        self._success_count += 1
        self._buffer.append(
            {
                "ts": datetime.now(UTC).isoformat(),
                "type": "success",
                "node": node_twin.mac,
                "features": list(update_data.keys()),
                "feature_count": len(update_data),
            }
        )

    def sample_failures(self, nodes: Any) -> None:
        """Call periodically to detect poll failures by comparing snapshots.

        Compares current poll/response/failed counts against previous snapshot.
        If poll_count increased but response_count didn't, that's a failure event.
        """
        for node in nodes:
            mac = node.mac
            current = (node.poll_count, node.response_count, node.failed_polls)
            prev = self._last_snapshot.get(mac)

            if prev is not None:
                prev_polls, prev_responses, _prev_failed = prev
                cur_polls, cur_responses, cur_failed = current

                # New polls happened but no new responses = failures
                new_polls = cur_polls - prev_polls
                new_responses = cur_responses - prev_responses
                new_failures = new_polls - new_responses

                if new_failures > 0:
                    self._failure_count += new_failures
                    self._buffer.append(
                        {
                            "ts": datetime.now(UTC).isoformat(),
                            "type": "failure",
                            "node": mac,
                            "new_failures": new_failures,
                            "consecutive_failures": cur_failed,
                            "status": node.status.value,
                        }
                    )

            self._last_snapshot[mac] = current

    def get_events(self, limit: Optional[int] = None) -> list[dict[str, Any]]:
        """Return recent poll trace events (newest first)."""
        events = list(reversed(self._buffer.get_all()))
        if limit:
            events = events[:limit]
        return events

    def get_stats(self) -> dict[str, Any]:
        """Return aggregate trace statistics."""
        return {
            "total_successes": self._success_count,
            "total_failures": self._failure_count,
            "buffer_size": len(self._buffer),
            "buffer_capacity": self._capacity,
        }
