# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Per-node stuck-transport duration monitor.

Used by MeshGateway.poll_node when stuck_transport_errno() returns a
non-None errno. It answers one question about one node: has it been stuck
long enough that it is waiting out a firmware-side rejoin? The gateway
records the two phases differently (a fresh ``errno_<sym>`` versus
``node_stuck_await_rejoin``), and the status and diag surfaces list the
stuck nodes from here.

Everything here is node-scope evidence, so nothing here authorises a
fleet-scope remedy: no context reset and no border-router restart.

Memory is bounded by the live registered_nodes count — entries
are added only on stuck-transport events for registered nodes
and cleared on the various trigger paths.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from src.core.shared.clock import duration_since_monotonic, monotonic


@dataclass(frozen=True)
class _StuckEntry:
    first_seen_at_monotonic: float
    errno: int


class NodeStuckMonitor:
    """Track per-node stuck-transport duration.

    Args:
        threshold_sec: How long a node stays stuck before it is reported as
                       awaiting its rejoin. Default 60.
    """

    def __init__(self, threshold_sec: float = 60.0) -> None:
        self._threshold = threshold_sec
        self._stuck_state: dict[str, _StuckEntry] = {}

    def set_threshold(self, threshold_sec: float) -> None:
        """Change the threshold, keeping every node's stuck state.

        A settings change forgives no node that is stuck already, and the
        monitor stays the one object its observers were given.
        """
        self._threshold = threshold_sec

    def on_stuck_errno(self, device_id: str, errno: int) -> bool:
        """Record a stuck-transport event; return whether the node is past the threshold.

        The first time a node is seen stuck, records the start time **and the
        errno at that moment** and returns False. Later calls return True once
        ``threshold_sec`` has elapsed since that first event; the errno argument
        on those calls is ignored, because the entry is created once and never
        updated. The stored errno is the one surfaced in diagnostics.
        """
        entry = self._stuck_state.get(device_id)
        if entry is None:
            self._stuck_state[device_id] = _StuckEntry(
                first_seen_at_monotonic=monotonic(),
                errno=errno,
            )
            return False
        return duration_since_monotonic(entry.first_seen_at_monotonic) >= self._threshold

    def on_successful_poll(self, device_id: str) -> None:
        """Clear any stuck state for a node that responded successfully."""
        self._stuck_state.pop(device_id, None)

    def on_rejoin(self, device_id: str) -> None:
        """Clear any stuck state when a node re-registers (the rejoin signal)."""
        self._stuck_state.pop(device_id, None)

    def on_node_unregistered(self, device_id: str) -> None:
        """Clear any stuck state when a node is removed from the registry."""
        self._stuck_state.pop(device_id, None)

    def stuck_duration(self, device_id: str) -> Optional[float]:
        """Return current stuck duration for a node in seconds, or None.

        Read-only inspection method for diagnostic endpoints.
        """
        entry = self._stuck_state.get(device_id)
        if entry is None:
            return None
        return duration_since_monotonic(entry.first_seen_at_monotonic)

    def stuck_node_count(self) -> int:
        """Read-only count of currently stuck nodes for diagnostics."""
        return len(self._stuck_state)

    def all_stuck_nodes(self) -> list[tuple[str, float, int]]:
        """Read-only snapshot of all currently stuck nodes for diagnostics.

        Returns a list of (device_id, stuck_duration_sec, errno) tuples.
        """
        return [
            (device_id, duration_since_monotonic(e.first_seen_at_monotonic), e.errno)
            for device_id, e in self._stuck_state.items()
        ]
