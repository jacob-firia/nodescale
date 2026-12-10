# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Poll result value objects.

Frozen dataclasses representing the outcome of a single device poll cycle,
including transport-level connectivity state.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ConnectivityInfo:
    """Transport-level connectivity state for a device."""

    status: str  # "online" | "offline" | "unknown"
    poll_count: int
    response_count: int
    failed_polls: int
    last_seen: float | None
    uri: str | None
    registered_at: float = 0.0  # epoch of first mesh discovery; 0.0 = unknown
    max_failed_polls: int = 3
    next_poll_at: float | None = None  # epoch of the next scheduled poll
    poll_interval_sec: float | None = None  # cadence that produced next_poll_at
    mesh: str | None = None  # the radio whose mesh the node is on
    link_mac: str | None = None  # the MAC of the radio the node is reached through on that mesh
    registrations_received: int = 0  # every registration the transport handled for this device
    registrations_repeated: int = 0  # those dropped as repeats, with no answer since the one before
    last_registration_at: float | None = None  # epoch of the latest registration


@dataclass(frozen=True, slots=True)
class PollResult:
    """Result of polling a single device in a poll cycle."""

    device_id: str
    success: bool
    raw_data: dict[str, dict[str, Any]] | None  # feature_name -> {prop: value}
    reason: str | None  # failure reason (if not success)
    connectivity: ConnectivityInfo
    is_full: bool = False  # True when the poll that produced this result was an fget
    forced_targets: dict[str, list[str]] | None = None
    """Name-keyed on-demand targets drained into the poll that produced this
    result by a force-read, or None for an ordinary poll."""
    forced_latency_ms: float | None = None
    """enqueue→response latency for the drained batch, milliseconds."""
