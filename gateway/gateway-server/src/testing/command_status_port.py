# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""RecordingCommandStatusPort — captures every transition for assertion.

Use in unit tests for CommandService and handler tests.
Mirrors RecordingSyncEventPort.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from src.core.observability.use_cases.event_kind import CommandStatus


class RecordingCommandStatusPort:
    """Captures every transition() call as a dict for test assertions."""

    def __init__(self) -> None:
        self.transitions: list[dict[str, Any]] = []

    def transition(
        self,
        *,
        command_id: UUID,
        new_status: CommandStatus,
        finished_at: datetime | None = None,
        message: str | None = None,
    ) -> bool:
        self.transitions.append(
            {
                "command_id": command_id,
                "new_status": new_status,
                "finished_at": finished_at,
                "message": message,
            }
        )
        return True

    def clear(self) -> None:
        self.transitions.clear()
