# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""MfotaCampaignHandler — CommandHandler wrapping the multicast FOTA campaign service.

A MULTICAST_FOTA command is one campaign: executing it enrolls the target set and
starts sending; cancelling it stops the campaign. Command.command_id is the
campaign id.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from src.core.devices.use_cases.commands.command_handle import CommandHandle
from src.core.observability.use_cases.event_kind import CommandStatus

if TYPE_CHECKING:
    from uuid import UUID

    from src.core.devices.use_cases.commands.command import Command
    from src.core.devices.use_cases.commands.command_status_port import CommandStatusPort
    from src.core.mfota.use_cases.campaign_service import MfotaCampaignService


class MfotaCampaignHandler:
    fleet_scoped = False

    def __init__(self, service: MfotaCampaignService, status_port: CommandStatusPort) -> None:
        self._service = service
        self._status = status_port

    def execute(self, command: Command) -> CommandHandle:
        params = command.parameters
        self._service.start_campaign(
            campaign_id=str(command.command_id),
            processor=params["processor"],
            version=params["version"],
            node_ids=list(command.target_set),
            rate_pps=params["rate_pps"],
            frag_size=params["frag_size"],
            parity=params["parity"],
            created_by=params["created_by"],
            mesh_id=params.get("mesh"),
        )
        self._status.transition(command_id=command.command_id, new_status=CommandStatus.IN_PROGRESS)
        return CommandHandle(
            command_id=command.command_id,
            initial_status=CommandStatus.IN_PROGRESS,
            accepted_at=datetime.now(tz=UTC),
        )

    def cancel(self, command_id: UUID, *, actor: str | None = None) -> bool:  # noqa: ARG002 — stops are not attributed
        if self._service.active_campaign_id() != str(command_id):
            return False
        self._service.stop()
        return True
