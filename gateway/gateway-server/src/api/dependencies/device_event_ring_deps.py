# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI dependency: resolve DeviceEventRing from app.state."""

from __future__ import annotations

from fastapi import Request  # noqa: TC002

from src.api.dependencies._resolver import _resolve_from_state
from src.core.observability.use_cases.device_event_ring import DeviceEventRing


async def get_device_event_ring(request: Request) -> DeviceEventRing:
    """Get the DeviceEventRing singleton from app.state.

    Raises:
        ApiError(503): if the ring is not initialized.
    """
    return _resolve_from_state(request, "device_event_ring", DeviceEventRing)
