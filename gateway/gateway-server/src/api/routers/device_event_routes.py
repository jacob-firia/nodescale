# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""GET /api/v1/devices/{device_id}/{events,commands} routes.

Two endpoints over the in-memory observability rings:

- ``GET /{device_id}/events``   — per-device DeviceEvent timeline. Filters
  by event_kind, source_kind, and source_subsystem; results newest-first
  and capped at ``limit`` (default 100, max 500).
- ``GET /{device_id}/commands`` — Commands where the device appears in
  ``target_set``. Used by the Device History tab so the UI can show the
  per-device command audit trail without joining client-side.

Both back onto in-memory rings (capacity 1000 by default); the oldest
entries fall off when a ring is full.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, Query

from src.api.authz.require import min_role

# FastAPI needs the enum types at module-level for Query() runtime validation;
# the TC001 / I001 ruff rules are explicitly suppressed for that reason.
# ruff: noqa: TC001
from src.api.dependencies import get_command_ring, get_device_event_ring
from src.core.auth.roles import Role
from src.core.observability.schemas import (
    CommandListResponse,
    DeviceEventListResponse,
    DeviceEventResponse,
)
from src.core.observability.use_cases.event_kind import EventKind
from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)
from src.infrastructure.response.envelope import ApiResponse, envelope

if TYPE_CHECKING:
    from src.core.observability.use_cases.command_ring import CommandRing
    from src.core.observability.use_cases.device_event import DeviceEvent
    from src.core.observability.use_cases.device_event_ring import DeviceEventRing

router = APIRouter()


def _to_response(event: DeviceEvent) -> DeviceEventResponse:
    return DeviceEventResponse(
        event_id=str(event.event_id),
        timestamp=event.timestamp,
        device_id=event.device_id,
        event_kind=event.event_kind,
        feature_set=event.feature_set,
        property_name=event.property_name,
        value=event.value,
        previous_value=event.previous_value,
        source_kind=event.source_kind,
        source_subsystem=event.source_subsystem,
        source_actor=event.source_actor,
        request_id=event.request_id,
        outcome=event.outcome,
        message=event.message,
    )


@router.get(
    "/{device_id}/events", response_model=ApiResponse[DeviceEventListResponse], dependencies=[min_role(Role.VIEWER)]
)
async def get_device_events(
    device_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    event_kind: list[EventKind] | None = Query(default=None, alias="eventKind"),
    source_kind: list[SourceKind] | None = Query(default=None, alias="sourceKind"),
    source_subsystem: list[SourceSubsystem] | None = Query(
        default=None,
        alias="sourceSubsystem",
    ),
    ring: DeviceEventRing = Depends(get_device_event_ring),
) -> ApiResponse[DeviceEventListResponse]:
    """Return events for one device, newest-first, with optional filters."""
    # Fetch without limit so the source_subsystem post-filter sees all
    # candidates (bounded by ring capacity ≈ 1000). Slicing before the
    # post-filter would under-deliver when mixed-kind events sit at the top.
    raw = ring.get_device_events(
        device_id,
        limit=None,
        event_kinds=set(event_kind) if event_kind else None,
        source_kinds=set(source_kind) if source_kind else None,
    )
    if source_subsystem:
        wanted = set(source_subsystem)
        raw = [e for e in raw if e.source_subsystem in wanted]
    has_more = len(raw) > limit
    items = [_to_response(e) for e in raw[:limit]]
    return envelope(
        DeviceEventListResponse(
            items=items,
            total_count=len(items),
            has_more=has_more,
        )
    )


@router.get(
    "/{device_id}/commands", response_model=ApiResponse[CommandListResponse], dependencies=[min_role(Role.VIEWER)]
)
async def get_device_commands(
    device_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    cmd_ring: CommandRing = Depends(get_command_ring),
) -> ApiResponse[CommandListResponse]:
    """Return Commands where ``device_id`` is in ``target_set``, newest-first."""
    # Function-local import: ``command_routes`` imports ``_to_response`` from
    # this module, so a top-level import here would form a cycle. The lazy
    # path only fires when the endpoint is hit and resolves cleanly.
    from src.api.routers.command_routes import _command_to_response

    cmds = cmd_ring.get_for_device(device_id, limit=None)
    has_more = len(cmds) > limit
    items = [_command_to_response(c) for c in cmds[:limit]]
    return envelope(
        CommandListResponse(
            items=items,
            total_count=len(items),
            has_more=has_more,
        )
    )
