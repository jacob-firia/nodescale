# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Dev feature FastAPI dependencies."""

from fastapi import Request

from src.api.dependencies._resolver import _resolve_from_state
from src.simulation.manager import MockNetManager


async def get_mocknet_manager(request: Request) -> MockNetManager:
    """Get MockNetManager from app.state.

    The manager is initialized in app.py's lifespan when DEV_ENABLE_DEV_ENDPOINTS is true.
    """
    return _resolve_from_state(request, "mocknet_manager", MockNetManager)
