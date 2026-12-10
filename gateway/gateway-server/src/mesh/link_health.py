# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Each mesh's poll success and border-router transmit time, read for the multicast guardrails.

The border router drops unicast silently when multicast oversubscribes the
broadcast dwell, so a falling poll success rate is the only sign a campaign is
starving everything else (firmware/docs/MulticastUpdate.md, "Design choices"). Satisfies ``LinkHealthPort``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping
    from datetime import datetime

    from src.mesh.performance_monitor import PerformanceMonitor


class LinkHealth:
    """Each mesh's poll success and its border router's transmit time.

    Args:
        performance_monitor: The per-node poll windows, keyed by node URI.
        read_tx_duration: Per mesh, how to read its border router's transmit
            time; a mesh missing here (a Thread mesh) reports None.
        mesh_by_uri: The mesh each polled node's URI is on, read when asked,
            so a node that moved meshes is counted on its current one.
    """

    def __init__(
        self,
        performance_monitor: PerformanceMonitor | None,
        read_tx_duration: Mapping[str, Callable[[], Awaitable[int | None]]],
        mesh_by_uri: Callable[[], Mapping[str, str]],
    ) -> None:
        self._monitor = performance_monitor
        self._read_tx_duration = read_tx_duration
        self._mesh_by_uri = mesh_by_uri

    def poll_success(self, mesh_id: str, since: datetime, until: datetime | None = None) -> float | None:
        """Polls answered / polls sent across ``mesh_id``'s nodes, over the completed windows in range."""
        if self._monitor is None:
            return None
        mesh_of = self._mesh_by_uri()
        polls = answered = 0.0
        for window in self._monitor.windows_since(since):
            if until is not None and window.timestamp > until:
                continue
            for uri, stats in window.nodes.items():
                if mesh_of.get(uri) != mesh_id:
                    continue
                requests = stats.get("requests") or 0
                rate = stats.get("success_rate")
                if requests and rate is not None:
                    polls += requests
                    answered += requests * rate / 100.0
        return round(answered / polls, 3) if polls else None

    async def tx_duration(self, mesh_id: str) -> int | None:
        read = self._read_tx_duration.get(mesh_id)
        if read is None:
            return None
        try:
            return await read()
        except Exception:  # noqa: BLE001 — a guardrail read never fails the status view
            return None
