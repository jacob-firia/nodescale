# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""NetworkRenameHandler — CommandHandler wrapping the Wi-SUN network rename.

A NETWORK_RENAME command is one rename: executing it starts sending the new
name to every online node, and cancelling it sends the old name back.
``Command.command_id`` is the rename's id. The route checks the rename can
start (``NetworkRename.preparing``) and executes the command inside that
check, so the handler only launches it.

The command ends when the rename does. A rename resumed after a
gateway-server restart has no command (the command ring is in memory), so
its end changes nothing here.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Optional, Protocol
from uuid import UUID

from src.core.devices.use_cases.commands.command_handle import CommandHandle
from src.core.observability.use_cases.event_kind import CommandStatus

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.devices.use_cases.commands.command import Command
    from src.core.devices.use_cases.commands.command_status_port import CommandStatusPort

_END_STATUS: dict[str, CommandStatus] = {
    "done": CommandStatus.COMPLETED,
    "rolled_back": CommandStatus.FAILED,
    "rollback_failed": CommandStatus.FAILED,
    "cancelled": CommandStatus.CANCELLED,
}


class NetworkRenamePort(Protocol):
    """What the handler needs of ``NetworkRename``."""

    def launch_job(self, job_id: str, new_name: str, actor: Optional[str]) -> None: ...

    def request_cancel(self, job_id: str) -> bool: ...

    def add_end_listener(self, listener: Callable[[str, str], None]) -> None: ...


class NetworkRenameHandler:
    # A rename targets the nodes online when it starts, and with none online it
    # still runs: it goes straight to waiting for the gateway's switch.
    fleet_scoped = True

    def __init__(self, service: NetworkRenamePort, status_port: CommandStatusPort) -> None:
        self._service = service
        self._status = status_port
        service.add_end_listener(self._on_end)

    def execute(self, command: Command) -> CommandHandle:
        self._service.launch_job(str(command.command_id), command.parameters["new_name"], command.source_actor)
        self._status.transition(command_id=command.command_id, new_status=CommandStatus.IN_PROGRESS)
        return CommandHandle(
            command_id=command.command_id,
            initial_status=CommandStatus.IN_PROGRESS,
            accepted_at=datetime.now(tz=UTC),
        )

    def cancel(self, command_id: UUID, *, actor: str | None = None) -> bool:  # noqa: ARG002 — cancels are not attributed
        return self._service.request_cancel(str(command_id))

    def _on_end(self, job_id: str, state: str) -> None:
        status = _END_STATUS.get(state)
        try:
            command_id = UUID(job_id)
        except ValueError:
            return
        if status is None:
            return
        self._status.transition(command_id=command_id, new_status=status, finished_at=datetime.now(tz=UTC))
