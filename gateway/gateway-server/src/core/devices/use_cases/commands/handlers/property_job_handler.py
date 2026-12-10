# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""PropertyJobHandler — the CommandHandler behind a fleet property write."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from src.core.devices.use_cases.commands.command_handle import CommandHandle
from src.core.observability.use_cases.event_kind import CommandStatus

if TYPE_CHECKING:
    from uuid import UUID

    from src.core.devices.use_cases.bulk_job_orchestrator import BulkJobOrchestrator
    from src.core.devices.use_cases.commands.command import Command
    from src.core.devices.use_cases.commands.command_status_port import CommandStatusPort


class PropertyJobHandler:
    """Runs a FLEET_SET_PROPERTIES command as a bulk property job.

    Translates the Command's parameters into the orchestrator's
    create_property_job call and its cancel into cancel_bulk_job.
    Command.command_id is reused as the job_id.
    """

    fleet_scoped = False

    def __init__(
        self,
        orchestrator: BulkJobOrchestrator,
        status_port: CommandStatusPort,
    ) -> None:
        self._orchestrator = orchestrator
        self._status = status_port

    def execute(self, command: Command) -> CommandHandle:
        self._orchestrator.create_property_job(
            target_ids=list(command.target_set),
            properties=command.parameters["properties"],
            command_id=command.command_id,
        )
        self._status.transition(
            command_id=command.command_id,
            new_status=CommandStatus.IN_PROGRESS,
        )
        return CommandHandle(
            command_id=command.command_id,
            initial_status=CommandStatus.IN_PROGRESS,
            accepted_at=datetime.now(tz=UTC),
        )

    def cancel(self, command_id: UUID, *, actor: str | None = None) -> bool:  # noqa: ARG002 — bulk jobs don't attribute cancels
        return self._orchestrator.cancel_bulk_job(str(command_id))
