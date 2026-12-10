# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Typed performance-window dataclass for the in-memory stats ring buffer.

PerformanceMonitor aggregates per-node mesh metrics over a rolling window
(default 60 seconds) and writes one StatsWindow per cycle into its ring
buffer. The inner ``nodes`` and ``totals`` payloads stay as nested dicts
because they are produced dynamically by ``NodeMetrics.get_stats()``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from datetime import datetime


@dataclass(frozen=True, slots=True)
class StatsWindow:
    """One completed mesh-performance aggregation window."""

    timestamp: datetime
    window_seconds: float
    nodes: dict[str, dict[str, Any]]
    totals: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "window_seconds": self.window_seconds,
            "nodes": self.nodes,
            "totals": self.totals,
        }
