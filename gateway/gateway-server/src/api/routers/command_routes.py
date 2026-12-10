# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""GET + DELETE /api/v1/commands/* routes.

Four endpoints over the in-memory CommandRing + DeviceEventRing:

- ``GET /{command_id}``       — single Command by ID (404 RFC 9457).
- ``GET /{command_id}/events`` — DeviceEvents linked by ``request_id``
  of the form ``cmd:{command_id}``; joins the two rings so the UI can
  show the per-command audit trail without a separate query.
- ``GET ``                    — cross-cutting Command list with
  optional ``actor``, ``status``, ``kind``, and ``sourceKind`` filters.
- ``DELETE /{command_id}``    — unified cancel endpoint for any Command kind;
  routes through CommandService so every engine (BulkJob, Rollout,
  Commissioning, and each a pack registers) is cancelled via its registered
  CommandHandler.
"""

# FastAPI needs the enum types and UUID at module-level for Query()/path-param
# runtime validation; the TC001 / TC003 ruff rules are explicitly suppressed.
# ruff: noqa: TC001, TC003

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from src.api.authz.require import min_role
from src.api.dependencies import get_command_ring, get_command_service, get_device_event_ring
from src.api.routers.device_event_routes import _to_response as _event_to_response
from src.core.auth.roles import Role
from src.core.observability.schemas import (
    CommandCancelResponse,
    CommandListResponse,
    CommandResponse,
    DeviceEventListResponse,
)
from src.core.observability.use_cases.event_kind import (
    CommandKind,
    CommandStatus,
)
from src.core.observability.use_cases.source_taxonomy import SourceKind
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope

if TYPE_CHECKING:
    from src.core.devices.use_cases.commands.command import Command
    from src.core.devices.use_cases.commands.command_service import CommandService
    from src.core.observability.use_cases.command_ring import CommandRing
    from src.core.observability.use_cases.device_event_ring import DeviceEventRing

router = APIRouter(prefix="/api/v1/commands", tags=["Commands"])


def _command_to_response(cmd: Command) -> CommandResponse:
    return CommandResponse(
        command_id=str(cmd.command_id),
        created_at=cmd.created_at,
        finished_at=cmd.finished_at,
        kind=cmd.kind,
        source_kind=cmd.source_kind,
        source_subsystem=cmd.source_subsystem,
        source_actor=cmd.source_actor,
        target_set=list(cmd.target_set),
        parameters=cmd.parameters,
        status=cmd.status,
        cancellation_contract=cmd.cancellation_contract,
        message=cmd.message,
        # Progress rollup is deferred — populated by a follow-up that
        # aggregates DeviceEvents by request_id when the UI needs it.
        progress=None,
    )


@router.get("/{command_id}", response_model=ApiResponse[CommandResponse], dependencies=[min_role(Role.VIEWER)])
async def get_command(
    command_id: UUID,
    ring: CommandRing = Depends(get_command_ring),
) -> ApiResponse[CommandResponse]:
    """Return one Command by ID. 404 RFC 9457 Problem Detail when missing."""
    cmd = ring.get_by_id(command_id)
    if cmd is None:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Command {command_id} not found",
            type_uri="urn:problem-type:command-not-found",
        )
    return envelope(_command_to_response(cmd))


@router.get(
    "/{command_id}/events", response_model=ApiResponse[DeviceEventListResponse], dependencies=[min_role(Role.VIEWER)]
)
async def get_command_events(
    command_id: UUID,
    limit: int = Query(default=500, ge=1, le=2000),
    event_ring: DeviceEventRing = Depends(get_device_event_ring),
) -> ApiResponse[DeviceEventListResponse]:
    """Return all DeviceEvents linked to one Command via ``request_id``."""
    all_events = event_ring.get_events_for_request_id(f"cmd:{command_id}")
    has_more = len(all_events) > limit
    items = [_event_to_response(e) for e in all_events[:limit]]
    return envelope(
        DeviceEventListResponse(
            items=items,
            total_count=len(items),
            has_more=has_more,
        )
    )


@router.get("", response_model=ApiResponse[CommandListResponse], dependencies=[min_role(Role.VIEWER)])
async def list_commands(
    limit: int = Query(default=100, ge=1, le=500),
    actor: str | None = Query(default=None),
    status: list[CommandStatus] | None = Query(default=None),
    kind: list[CommandKind] | None = Query(default=None),
    source_kind: list[SourceKind] | None = Query(default=None, alias="sourceKind"),
    ring: CommandRing = Depends(get_command_ring),
) -> ApiResponse[CommandListResponse]:
    """Return a cross-cutting list of Commands, newest-first, with filters."""
    # Fetch without limit so the source_kind post-filter sees all candidates
    # (bounded by ring capacity ≈ 500). Slicing before the post-filter would
    # under-deliver when mixed-kind commands sit at the top of the ring.
    cmds = ring.get_recent(
        limit=None,
        actor=actor,
        statuses=set(status) if status else None,
        kinds=set(kind) if kind else None,
    )
    if source_kind:
        wanted = set(source_kind)
        cmds = [c for c in cmds if c.source_kind in wanted]
    has_more = len(cmds) > limit
    items = [_command_to_response(c) for c in cmds[:limit]]
    return envelope(
        CommandListResponse(
            items=items,
            total_count=len(items),
            has_more=has_more,
        )
    )


@router.delete(
    "/{command_id}", response_model=ApiResponse[CommandCancelResponse], dependencies=[min_role(Role.OPERATOR)]
)
async def cancel_command(
    command_id: UUID,
    command_service: CommandService = Depends(get_command_service),
) -> ApiResponse[CommandCancelResponse]:
    """Unified cancel endpoint for any Command kind.

    Routes through CommandService so every registered engine (BulkJob,
    Rollout, Commissioning, and each a pack registers) is cancelled via its
    CommandHandler. Returns 404 when the command is not in the ring,
    422 when it is already in a terminal state.
    """
    command = command_service.get_command(command_id)
    if command is None:
        raise ApiError(
            status=404,
            title="Command Not Found",
            detail=f"Command {command_id} not in ring or expired",
            type_uri="urn:problem-type:command-not-found",
        )
    if command.status in CommandStatus.terminal_set():
        raise ApiError(
            status=422,
            title="Command Already Terminal",
            detail=f"Command status is {command.status.value}",
            type_uri="urn:problem-type:command-already-terminal",
        )

    result = command_service.cancel(command_id)
    status_after = CommandStatus.CANCELLED if result.cancelled else command.status

    return envelope(
        CommandCancelResponse(
            command_id=command_id,
            cancelled=result.cancelled,
            contract=result.contract,
            status_after=status_after,
            message=result.message,
        )
    )
