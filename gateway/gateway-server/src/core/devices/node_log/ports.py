# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What the node log keeps, and the store that keeps it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.core.devices.node_log.dictionary import LogFormat


@dataclass(frozen=True, slots=True)
class StoredLogRecord:
    """One record as the gateway keeps it: raw, with its place in the node's ring."""

    device_id: str
    ring_id: int
    seq: int
    record: bytes  # the length byte, then the record (shared/log_record.py)
    level: int
    source: int
    uptime_ms: int
    boot_epoch: float | None  # the epoch of the boot it was logged in, when the gateway saw it
    received_at: float
    lost_before: int


class NodeLogRepoPort(Protocol):
    def add_records(self, records: list[StoredLogRecord]) -> int:
        """Keep these, skipping any already kept (same device, ring and sequence); returns how many were new."""
        ...

    def records(self, device_id: str, *, limit: int) -> list[StoredLogRecord]:
        """The device's newest records, newest first (in the order they were kept)."""
        ...

    def resume_point(self, device_id: str) -> tuple[int, int] | None:
        """``(ring_id, next sequence)`` of the device's newest record, or None."""
        ...

    def prune(self, device_id: str, *, keep: int) -> int:
        """Drop all but the newest @p keep of the device's records; returns how many went."""
        ...

    def formats(self) -> list[LogFormat]:
        """Every format kept."""
        ...

    def add_formats(self, formats: list[LogFormat]) -> None:
        """Keep these formats (already known ones are skipped)."""
        ...
