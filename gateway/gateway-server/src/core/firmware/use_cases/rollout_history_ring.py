# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""In-memory ring buffer for finalized rollout history.

Replaces database-backed rollout history to eliminate flash writes on the
edge gateway. Entries are capped at max_entries (default 200) and lost on
reboot. Follows the EventLog pattern in src.core.shared.bulk_jobs.event_log.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from src.core.shared.ring_buffer import RingBuffer


@dataclass
class RolloutHistoryEntry:
    """Summary of a finalized rollout for the history list."""

    rollout_id: str
    status: str
    firmware_targets: dict[str, str]
    total_devices: int
    devices_completed: int
    devices_failed: int
    created_at: datetime
    finalized_at: datetime
    node_ids: list[str] = field(default_factory=list)


class RolloutHistoryRing:
    """Capped in-memory history of finalized rollouts backed by RingBuffer."""

    def __init__(self, max_entries: int = 200):
        self._entries: RingBuffer[RolloutHistoryEntry] = RingBuffer(max_entries)

    def record(
        self,
        *,
        rollout_id: str,
        status: str,
        firmware_targets: dict[str, str],
        total_devices: int,
        devices_completed: int,
        devices_failed: int,
        created_at: datetime,
        finalized_at: datetime,
        node_ids: list[str] | None = None,
    ) -> RolloutHistoryEntry:
        entry = RolloutHistoryEntry(
            rollout_id=rollout_id,
            status=status,
            firmware_targets=firmware_targets,
            total_devices=total_devices,
            devices_completed=devices_completed,
            devices_failed=devices_failed,
            created_at=created_at,
            finalized_at=finalized_at,
            node_ids=node_ids or [],
        )
        self._entries.append(entry)
        return entry

    def get_all(self) -> list[RolloutHistoryEntry]:
        return self._entries.get_all()

    def get_by_id(self, rollout_id: str) -> Optional[RolloutHistoryEntry]:
        matches = self._entries.query(lambda e: e.rollout_id == rollout_id)
        return matches[0] if matches else None

    @property
    def total_count(self) -> int:
        return len(self._entries)
