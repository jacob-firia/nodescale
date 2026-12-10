# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""MfotaUpdateHandler: the CommandHandler wrapping the multicast update service.

A MULTICAST_UPDATE command is one update: executing it starts the update's first
step; cancelling it cancels the update. Command.command_id is the update id. The
command completes when the update does: COMPLETED when every node was updated,
PARTIAL when some were not, CANCELLED when the operator cancelled it.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID

from src.core.devices.use_cases.commands.command_handle import CommandHandle
from src.core.mfota.entities import UpdateStatus
from src.core.observability.use_cases.event_kind import CommandStatus

if TYPE_CHECKING:
    from src.core.devices.use_cases.commands.command import Command
    from src.core.devices.use_cases.commands.command_status_port import CommandStatusPort
    from src.core.mfota.entities import Update
    from src.core.mfota.use_cases.update_service import MulticastUpdateService


class MfotaUpdateHandler:
    fleet_scoped = False

    def __init__(self, service: MulticastUpdateService, status_port: CommandStatusPort) -> None:
        self._service = service
        self._status = status_port
        service.on_finished(self._finished)

    def execute(self, command: Command) -> CommandHandle:
        params = command.parameters
        self._service.start_update(
            update_id=str(command.command_id),
            targets=dict(params["targets"]),
            node_ids=list(command.target_set),
            created_by=params["created_by"],
            mesh_id=params.get("mesh"),
        )
        self._status.transition(command_id=command.command_id, new_status=CommandStatus.IN_PROGRESS)
        return CommandHandle(
            command_id=command.command_id,
            initial_status=CommandStatus.IN_PROGRESS,
            accepted_at=datetime.now(tz=UTC),
        )

    def cancel(self, command_id: UUID, *, actor: str | None = None) -> bool:  # noqa: ARG002 (cancels are not attributed)
        if self._service.active_update_id() != str(command_id):
            return False
        self._service.cancel()
        return True

    def _finished(self, update: Update) -> None:
        try:
            command_id = UUID(update.update_id)
        except ValueError:
            return
        not_updated = len(update.not_updated_ids())
        if update.status is UpdateStatus.CANCELLED:
            status = CommandStatus.CANCELLED
        elif not_updated == 0:
            status = CommandStatus.COMPLETED
        elif not_updated < len(update.node_ids):
            status = CommandStatus.PARTIAL
        else:
            status = CommandStatus.FAILED
        self._status.transition(
            command_id=command_id,
            new_status=status,
            finished_at=datetime.now(tz=UTC),
            message=f"{len(update.node_ids) - not_updated} of {len(update.node_ids)} updated",
        )
