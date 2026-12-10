# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""CommandRingStatusPort — adapter implementing CommandStatusPort via CommandRing.

Refuses any transition out of a terminal status (COMPLETED, PARTIAL, FAILED,
CANCELLED) — once terminal, a command's status is immutable.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import TYPE_CHECKING

from src.core.observability.use_cases.event_kind import CommandStatus

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from src.core.observability.use_cases.command_ring import CommandRing

log = logging.getLogger(__name__)


class CommandRingStatusPort:
    """Adapter implementing CommandStatusPort by writing to CommandRing.

    Injected into handlers so they can report Command status transitions
    without reaching into the ring directly.

    Enforces the terminal-status invariant: transitions away from COMPLETED,
    PARTIAL, FAILED, or CANCELLED are refused and logged as warnings.
    """

    def __init__(self, command_ring: CommandRing) -> None:
        self._ring = command_ring

    def transition(
        self,
        *,
        command_id: UUID,
        new_status: CommandStatus,
        finished_at: datetime | None = None,
        message: str | None = None,
    ) -> bool:
        existing = self._ring.get_by_id(command_id)
        if existing is None:
            return False
        if existing.status in CommandStatus.terminal_set():
            log.warning(
                "Refusing CommandRingStatusPort.transition from terminal status",
                extra={
                    "command_id": str(command_id),
                    "current_status": existing.status.value,
                    "requested_status": new_status.value,
                },
            )
            return False
        return self._ring.update(replace(existing, status=new_status, finished_at=finished_at, message=message))
