# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""DeviceEventRing — in-memory ring buffer for DeviceEvents.

Single global ring (capacity 1000 by default) with filtered query methods.
The oldest events fall off when it is full.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Any

from src.core.shared.ring_buffer import RingBuffer

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.observability.use_cases.device_event import DeviceEvent
    from src.core.observability.use_cases.event_kind import EventKind
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )


class DeviceEventRing:
    """In-memory ring of DeviceEvents with filtered query methods."""

    def __init__(self, capacity: int = 1000) -> None:
        self._buffer: RingBuffer[DeviceEvent] = RingBuffer(capacity=capacity)
        self._capacity = capacity
        self._observers: list[Callable[[DeviceEvent], None]] = []

    def add_observer(self, callback: Callable[[DeviceEvent], None]) -> None:
        """Register a callback invoked with each DeviceEvent on append().

        Observer exceptions are swallowed so a faulty subscriber cannot break
        the producer's event-recording path.
        """
        self._observers.append(callback)

    def append(self, event: DeviceEvent) -> None:
        """Append a new event; oldest evicted if capacity exceeded."""
        self._buffer.append(event)
        for cb in self._observers:
            with contextlib.suppress(Exception):
                cb(event)

    def get_recent(
        self,
        limit: int | None = None,
        *,
        event_kinds: set[EventKind] | None = None,
        source_kinds: set[SourceKind] | None = None,
        source_subsystems: set[SourceSubsystem] | None = None,
    ) -> list[DeviceEvent]:
        """Return events newest-first, optionally filtered."""
        events = list(reversed(self._buffer.get_all()))
        if event_kinds is not None:
            events = [e for e in events if e.event_kind in event_kinds]
        if source_kinds is not None:
            events = [e for e in events if e.source_kind in source_kinds]
        if source_subsystems is not None:
            events = [e for e in events if e.source_subsystem in source_subsystems]
        if limit is not None:
            events = events[:limit]
        return events

    def get_device_events(
        self,
        device_id: str,
        limit: int | None = None,
        *,
        event_kinds: set[EventKind] | None = None,
        source_kinds: set[SourceKind] | None = None,
    ) -> list[DeviceEvent]:
        """Return events for one device, newest-first, optionally filtered."""
        events = [e for e in reversed(self._buffer.get_all()) if e.device_id == device_id]
        if event_kinds is not None:
            events = [e for e in events if e.event_kind in event_kinds]
        if source_kinds is not None:
            events = [e for e in events if e.source_kind in source_kinds]
        if limit is not None:
            events = events[:limit]
        return events

    def get_events_for_request_id(self, request_id: str) -> list[DeviceEvent]:
        """Return all events linked by request_id, newest-first."""
        return [e for e in reversed(self._buffer.get_all()) if e.request_id == request_id]

    def get_stats(self) -> dict[str, Any]:
        events = self._buffer.get_all()
        return {
            "total_events": len(events),
            "capacity": self._capacity,
            "unique_devices": len({e.device_id for e in events}),
        }

    def clear(self) -> None:
        """Remove all events from the ring (primarily for testing)."""
        self._buffer.clear()

    def __len__(self) -> int:
        return len(self._buffer)
