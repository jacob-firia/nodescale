# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""CommandRing — in-memory ring buffer for Commands.

Stores Command records keyed by command_id with filtered query methods.
Supports `update()` to replace a Command in place when its status
transitions (PENDING → IN_PROGRESS → COMPLETED, etc.).
"""

from __future__ import annotations

import contextlib
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from src.core.shared.ring_buffer import RingBuffer

if TYPE_CHECKING:
    from collections.abc import Callable
    from uuid import UUID

    from src.core.devices.use_cases.commands.command import Command
    from src.core.observability.use_cases.event_kind import (
        CommandKind,
        CommandStatus,
    )


class CommandRing:
    """In-memory ring of Commands with id-based update."""

    def __init__(self, capacity: int = 1000) -> None:
        self._buffer: RingBuffer[Command] = RingBuffer(capacity=capacity)
        self._capacity = capacity
        self._by_id: dict[UUID, Command] = {}
        self._status_observers: list[Callable] = []

    def add_status_observer(self, callback: Callable) -> None:
        """Register a callback invoked with (command, prev_status, new_status) on each status change.

        Observer exceptions are swallowed so a faulty subscriber cannot break the
        producer's status-mutation path.
        """
        self._status_observers.append(callback)

    def update_status(self, command_id: UUID, new_status: CommandStatus) -> bool:
        """Transition a Command's status and notify observers.

        Returns False if command_id is not found. Observers receive the updated
        Command plus prev_status and new_status. Observer exceptions are swallowed.
        Same-status calls are a no-op (observers not fired, returns True).
        """
        existing = self._by_id.get(command_id)
        if existing is None:
            return False
        prev_status = existing.status
        if prev_status == new_status:
            return True
        updated = replace(existing, status=new_status)
        self.update(updated)
        for cb in self._status_observers:
            with contextlib.suppress(Exception):
                cb(updated, prev_status, new_status)
        return True

    def append(self, command: Command) -> None:
        """Add a new Command; evicts oldest if capacity exceeded."""
        # Evict the oldest from _by_id if the ring is full and the about-to-evict
        # event is still in the buffer.
        if len(self._buffer) >= self._capacity:
            buffer_contents = self._buffer.get_all()
            oldest = buffer_contents[0] if buffer_contents else None
            if oldest is not None:
                self._by_id.pop(oldest.command_id, None)
        self._buffer.append(command)
        self._by_id[command.command_id] = command

    def update(self, command: Command) -> bool:
        """Replace an existing Command in place. Returns False if not found."""
        if command.command_id not in self._by_id:
            return False
        # Update the buffer copy by walking the deque
        all_cmds = self._buffer.get_all()
        for i, c in enumerate(all_cmds):
            if c.command_id == command.command_id:
                # Rebuild buffer with the replaced entry
                self._buffer.clear()
                for j, existing in enumerate(all_cmds):
                    if j == i:
                        self._buffer.append(command)
                    else:
                        self._buffer.append(existing)
                self._by_id[command.command_id] = command
                return True
        return False

    def get_by_id(self, command_id: UUID) -> Command | None:
        return self._by_id.get(command_id)

    def get_recent(
        self,
        limit: int | None = None,
        *,
        actor: str | None = None,
        statuses: set[CommandStatus] | None = None,
        kinds: set[CommandKind] | None = None,
    ) -> list[Command]:
        """Return Commands newest-first, optionally filtered."""
        cmds = list(reversed(self._buffer.get_all()))
        if actor is not None:
            cmds = [c for c in cmds if c.source_actor == actor]
        if statuses is not None:
            cmds = [c for c in cmds if c.status in statuses]
        if kinds is not None:
            cmds = [c for c in cmds if c.kind in kinds]
        if limit is not None:
            cmds = cmds[:limit]
        return cmds

    def get_for_device(self, device_id: str, limit: int | None = None) -> list[Command]:
        """Return Commands where device_id is in target_set, newest-first."""
        cmds = [c for c in reversed(self._buffer.get_all()) if device_id in c.target_set]
        if limit is not None:
            cmds = cmds[:limit]
        return cmds

    def get_stats(self) -> dict[str, Any]:
        return {
            "total_commands": len(self._buffer),
            "capacity": self._capacity,
        }

    def __len__(self) -> int:
        return len(self._buffer)
