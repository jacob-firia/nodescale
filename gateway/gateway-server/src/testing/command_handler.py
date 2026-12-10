# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FakeCommandHandler — minimal CommandHandler for CommandService unit tests."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.core.devices.use_cases.commands.command_handle import CommandHandle
from src.core.observability.use_cases.event_kind import CommandStatus

if TYPE_CHECKING:
    from uuid import UUID

    from src.core.devices.use_cases.commands.command import Command


class FakeCommandHandler:
    """Records execute/cancel calls; returns configurable results."""

    def __init__(
        self,
        *,
        cancel_return: bool = True,
        execute_raises: Exception | None = None,
        fleet_scoped: bool = False,
    ) -> None:
        self.fleet_scoped = fleet_scoped
        self.execute_calls: list[Any] = []
        self.cancel_calls: list[Any] = []
        self.cancel_actors: list[str | None] = []
        self.cancel_return = cancel_return
        self.execute_raises = execute_raises

    def execute(self, command: Command) -> CommandHandle:
        self.execute_calls.append(command)
        if self.execute_raises is not None:
            raise self.execute_raises
        return CommandHandle(
            command_id=command.command_id,
            initial_status=CommandStatus.IN_PROGRESS,
            accepted_at=datetime.now(tz=UTC),
        )

    def cancel(self, command_id: UUID, *, actor: str | None = None) -> bool:
        self.cancel_calls.append(command_id)
        self.cancel_actors.append(actor)
        return self.cancel_return
