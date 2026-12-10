# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI dependency for DeviceEventLog injection."""

from __future__ import annotations

from fastapi import Request  # noqa: TC002

from src.api.dependencies._resolver import _resolve_from_state
from src.core.observability.use_cases.event_log import DeviceEventLog


async def get_device_event_log(request: Request) -> DeviceEventLog:
    """Retrieve DeviceEventLog from app state.

    Raises:
        ApiError(503): if the event log is not initialized.
    """
    return _resolve_from_state(request, "device_event_log", DeviceEventLog)
