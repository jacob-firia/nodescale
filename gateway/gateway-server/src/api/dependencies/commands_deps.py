# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Commands manager dependency."""

from __future__ import annotations

from typing import Any

from fastapi import Request  # noqa: TC002

from src.api.dependencies._resolver import _resolve_from_state
from src.core.devices.use_cases.property_sync_manager import CommandsManager


async def get_commands_manager(request: Request) -> CommandsManager:
    """Get CommandsManager singleton from app.state.

    Raises:
        ApiError(503): if the manager is not initialized.
    """
    return _resolve_from_state(request, "commands_manager", CommandsManager)


def get_command_service(request: Request) -> Any:
    """Get CommandService singleton from app.state.

    Raises:
        ApiError(503): if the service is not initialized.
    """
    return _resolve_from_state(request, "command_service", object)
