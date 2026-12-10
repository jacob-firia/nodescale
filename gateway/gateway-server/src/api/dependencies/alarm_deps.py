# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Alarm FastAPI dependencies."""

from __future__ import annotations

from fastapi import Request  # noqa: TC002

from src.api.dependencies._resolver import _resolve_from_state
from src.core.alarms.use_cases.alarm_manager import AlarmConfigCache


async def get_alarm_config_cache(request: Request) -> AlarmConfigCache:
    """Get AlarmConfigCache singleton from app.state.

    Returns:
        AlarmConfigCache instance

    Raises:
        ApiError: 503 if not initialized
    """
    return _resolve_from_state(request, "alarm_config_cache", AlarmConfigCache)
