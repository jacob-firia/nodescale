# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI dependency: resolve the SyncEventPort emit adapter from app.state."""

from __future__ import annotations

from fastapi import Request  # noqa: TC002

from src.api.dependencies._resolver import _resolve_from_state
from src.core.observability.use_cases.sync_event_port import SyncEventPort


def get_sync_event_port(request: Request) -> SyncEventPort:
    """Get the SyncEventPort emission adapter singleton from app.state.

    Raises:
        ApiError(503): if the port is not initialized.
    """
    return _resolve_from_state(request, "sync_event_port", SyncEventPort)
