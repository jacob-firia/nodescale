# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI dependency: resolve CommandRing from app.state."""

from __future__ import annotations

from fastapi import Request  # noqa: TC002

from src.api.dependencies._resolver import _resolve_from_state
from src.core.observability.use_cases.command_ring import CommandRing


async def get_command_ring(request: Request) -> CommandRing:
    """Get the CommandRing singleton from app.state.

    Raises:
        ApiError(503): if the ring is not initialized.
    """
    return _resolve_from_state(request, "command_ring", CommandRing)
