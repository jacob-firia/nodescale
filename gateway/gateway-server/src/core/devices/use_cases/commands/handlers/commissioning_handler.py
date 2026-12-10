# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""CommissioningHandler — CommandHandler wrapping BulkCommissioningService."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from src.core.commissioning.use_cases.schemas import JobStatus
from src.core.devices.use_cases.commands.command_handle import CommandHandle
from src.core.observability.use_cases.event_kind import CommandStatus

if TYPE_CHECKING:
    from uuid import UUID

    from src.core.commissioning.use_cases.services.bulk_commissioning_service import BulkCommissioningService
    from src.core.devices.use_cases.commands.command import Command
    from src.core.devices.use_cases.commands.command_status_port import CommandStatusPort


class CommissioningHandler:
    """Wraps BulkCommissioningService to implement the CommandHandler protocol.

    Translates between Command shape (kind=COMMISSION + parameters dict) and
    the service's create_install_params_job/cancel_job signatures.
    Command.command_id is reused as the engine's job_id.
    """

    fleet_scoped = False

    def __init__(
        self,
        bulk_commissioning_service: BulkCommissioningService,
        status_port: CommandStatusPort,
    ) -> None:
        self._service = bulk_commissioning_service
        self._status = status_port

    def execute(self, command: Command) -> CommandHandle:
        params = command.parameters
        self._service.create_install_params_job(
            node_ids=list(command.target_set),
            install_params=params["install_params"],
            timeout_seconds=params.get("timeout_seconds", 1800),
            job_id=command.command_id,
            # Falls back to what request context reports for an unauthenticated
            # call, so the audit rows this job writes say "unknown" rather than
            # naming nobody at all.
            actor=command.source_actor or "unknown",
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

    def cancel(self, command_id: UUID, *, actor: str | None = None) -> bool:  # noqa: ARG002 — commissioning doesn't attribute cancels
        job = self._service.cancel_job(str(command_id))
        return job is not None and job.status == JobStatus.CANCELLED
