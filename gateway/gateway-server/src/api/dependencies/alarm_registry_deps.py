# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""AlarmRegistry FastAPI dependency.

BRIDGE PATTERN:
- get_alarm_registry() retrieves the singleton from app.state
"""

from __future__ import annotations

from fastapi import Request  # noqa: TC002

from src.api.dependencies._resolver import _resolve_from_state
from src.core.alarms.use_cases.alarm_manager import AlarmRegistry


async def get_alarm_registry(request: Request) -> AlarmRegistry:
    """Get AlarmRegistry singleton from app.state.

    The AlarmRegistry holds one AlarmManager per node_id,
    replacing the pattern of NodeManager -> Node -> alarm_manager.

    Returns:
        AlarmRegistry instance

    Raises:
        ApiError: 503 if registry not initialized
    """
    return _resolve_from_state(request, "alarm_registry", AlarmRegistry)
