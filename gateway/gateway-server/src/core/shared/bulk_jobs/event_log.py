# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""In-memory ring buffer for audit events.

Replaces database-backed audit logging to eliminate flash writes.
Events are capped at max_events (default 500) and lost on reboot.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from src.core.shared.clock import now
from src.core.shared.ring_buffer import RingBuffer


@dataclass
class AuditEvent:
    """A single audit event for a bulk job action."""

    id: int
    job_id: str
    event_type: str
    actor: str
    timestamp: datetime
    details: Optional[dict[str, Any]] = None


class EventLog:
    """Capped in-memory event log backed by RingBuffer.

    Each recorded event gets a monotonically increasing ``id`` that is unique
    within this ``EventLog`` instance (counter resets on process restart, since
    the ring buffer is in-memory only). Per-instance — distinct ``EventLog``
    instances do not share an id namespace.
    """

    def __init__(self, max_events: int = 500):
        self._events: RingBuffer[AuditEvent] = RingBuffer(max_events)
        self._next_id: int = 0

    def record(
        self,
        job_id: str,
        event_type: str,
        actor: str = "system",
        details: Optional[dict[str, Any]] = None,
    ) -> AuditEvent:
        event = AuditEvent(
            id=self._next_id,
            job_id=job_id,
            event_type=event_type,
            actor=actor,
            timestamp=now(),
            details=details,
        )
        self._next_id += 1
        self._events.append(event)
        return event

    def get_events(self, job_id: str) -> list[AuditEvent]:
        return self._events.query(lambda e: e.job_id == job_id)

    def get_all_events(self) -> list[AuditEvent]:
        return self._events.get_all()

    @property
    def total_count(self) -> int:
        return len(self._events)
