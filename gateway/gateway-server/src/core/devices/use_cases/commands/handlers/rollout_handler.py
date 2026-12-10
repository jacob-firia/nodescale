# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""RolloutHandler — CommandHandler wrapping RolloutCoordinator."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from src.core.devices.use_cases.commands.command_handle import CommandHandle
from src.core.firmware.constants import (
    DEFAULT_ROLLOUT_ARM_TIMEOUT_SEC,
    DEFAULT_ROLLOUT_MAX_CONCURRENT,
    DEFAULT_ROLLOUT_STALL_TIMEOUT_SEC,
)
from src.core.observability.use_cases.event_kind import CommandStatus

if TYPE_CHECKING:
    from uuid import UUID

    from src.core.devices.use_cases.commands.command import Command
    from src.core.devices.use_cases.commands.command_status_port import CommandStatusPort
    from src.core.firmware.use_cases.rollout_coordinator import RolloutCoordinator


class RolloutHandler:
    """Wraps RolloutCoordinator to implement the CommandHandler protocol.

    Translates between Command shape (kind + parameters dict) and the
    coordinator's existing start_rollout/cancel_rollout_sync signatures.
    Command.command_id is used as the rollout_id.
    """

    fleet_scoped = False

    def __init__(
        self,
        coordinator: RolloutCoordinator,
        status_port: CommandStatusPort,
    ) -> None:
        self._coordinator = coordinator
        self._status = status_port

    def execute(self, command: Command) -> CommandHandle:
        params = command.parameters
        self._coordinator.start_rollout(
            rollout_id=str(command.command_id),
            node_ids=list(command.target_set),
            firmware_targets=params["firmware_targets"],
            stage_percentages=params.get("stage_percentages", [100]),
            auto_advance_stages=params.get("auto_advance", True),
            auto_pause_threshold=params.get("auto_pause_threshold"),
            created_by=params.get("created_by", "system"),
            scheduled_for=params.get("scheduled_for"),
            trigger_timeout_sec=params.get("trigger_timeout_sec", 30),
            stall_timeout_sec=params.get("stall_timeout_sec", DEFAULT_ROLLOUT_STALL_TIMEOUT_SEC),
            max_retries=params.get("max_retries", 3),
            max_concurrent=params.get("max_concurrent", DEFAULT_ROLLOUT_MAX_CONCURRENT),
            soak_time_minutes=params.get("soak_min", 0),
            min_success_rate=params.get("min_success"),
            arm_timeout_sec=params.get("arm_timeout_sec", DEFAULT_ROLLOUT_ARM_TIMEOUT_SEC),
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

    def cancel(self, command_id: UUID, *, actor: str | None = None) -> bool:  # noqa: ARG002 — rollouts don't attribute cancels
        return self._coordinator.cancel_rollout_sync(str(command_id))
