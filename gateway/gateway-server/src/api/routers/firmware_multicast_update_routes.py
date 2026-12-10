# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Multicast update API routes (``/api/v1/firmware/multicast/update``).

An update is a MULTICAST_UPDATE command: starting one goes through the
CommandService, as every command does, and cancelling it cancels that command. Pause,
resume, apply-now and the reads go to the update service directly.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, NoReturn
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request

from src.api.authz.require import min_role, require_role
from src.api.dependencies import get_command_service, get_mfota_update_service, mfota_service_if_any
from src.api.dependencies.wisun_deps import refuse_while_renaming
from src.api.schemas.multicast_requests import StartMulticastUpdateRequest  # noqa: TC001 (body parsing)
from src.core.auth.roles import Role
from src.core.devices.use_cases.commands.command import Command
from src.core.firmware.rules.image_targets import image_processors
from src.core.mfota.schemas import (
    MulticastUpdateActionResponse,
    MulticastUpdateNode,
    MulticastUpdateStatusResponse,
    UpdateCandidatesResponse,
)
from src.core.mfota.use_cases.campaign_service import CampaignConflictError, CampaignError
from src.core.observability.use_cases.event_kind import CancellationContract, CommandKind, CommandStatus
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope

router = APIRouter(prefix="/multicast/update")


def _raise(exc: CampaignError) -> NoReturn:
    if isinstance(exc, CampaignConflictError):
        raise ApiError(
            status=409, title="Conflict", detail=str(exc), type_uri="urn:problem-type:multicast-conflict"
        ) from exc
    raise ApiError(
        status=400, title="Bad Request", detail=str(exc), type_uri="urn:problem-type:multicast-invalid"
    ) from exc


def _action(update: Any) -> ApiResponse[MulticastUpdateActionResponse]:
    return envelope(MulticastUpdateActionResponse(update_id=update.update_id, status=update.status.value))


@router.get("", response_model=ApiResponse[MulticastUpdateStatusResponse], dependencies=[min_role(Role.VIEWER)])
async def get_multicast_update(
    service: Any = Depends(get_mfota_update_service),
) -> ApiResponse[MulticastUpdateStatusResponse]:
    """The latest multicast update, with its steps and counts, or null when none has run."""
    return envelope(MulticastUpdateStatusResponse(update=service.status()))


@router.get("/devices", response_model=ApiResponse[list[MulticastUpdateNode]], dependencies=[min_role(Role.VIEWER)])
async def get_multicast_update_devices(
    service: Any = Depends(get_mfota_update_service),
) -> ApiResponse[list[MulticastUpdateNode]]:
    """Each of the latest update's nodes: where it stands, or why it was not updated."""
    return envelope(service.devices())


@router.get("/candidates", response_model=ApiResponse[UpdateCandidatesResponse], dependencies=[min_role(Role.VIEWER)])
async def get_multicast_update_candidates(
    request: Request,
    app: str | None = Query(None, description="Application bundle to install, <app>@<version>"),
    mesh: str | None = Query(None, description="Mesh the update would send on; default the Wi-SUN mesh"),
    service: Any = Depends(get_mfota_update_service),
) -> ApiResponse[UpdateCandidatesResponse]:
    """Every commissioned node, with whether an update of these targets on this mesh takes it by default.

    Each image target (``GET /api/v1/firmware/targets``) is a parameter of its own
    id, its value the library version to install (``?main=1.3&app=envsensor@0.3.0``);
    the targets are the product's, so they are read from the query rather than
    declared here.
    """
    images = {k: v for k in image_processors() if (v := request.query_params.get(k))}
    targets = {**images, **({"app": app} if app else {})}
    try:
        return envelope(service.candidates(targets, mesh))
    except CampaignError as exc:
        _raise(exc)


@router.post(
    "/start",
    response_model=ApiResponse[MulticastUpdateActionResponse],
    status_code=201,
    dependencies=[min_role(Role.OPERATOR), Depends(refuse_while_renaming("a multicast update"))],
)
async def start_multicast_update(
    body: StartMulticastUpdateRequest,
    command_service: Any = Depends(get_command_service),
    user: dict[str, Any] = Depends(require_role(Role.OPERATOR)),
    mfota: Any = Depends(mfota_service_if_any),
) -> ApiResponse[MulticastUpdateActionResponse]:
    """Start an update: each kind it carries is broadcast to the chosen nodes and applied in turn."""
    from src.infrastructure.server.request_context import get_auth_source, get_client_ip

    if mfota is not None:
        # The command checks each image synchronously; they are read here, off the event loop.
        await mfota.read_ahead(dict(body.targets))

    display_name = user.get("display_name", user["username"])
    command = Command(
        command_id=uuid4(),
        created_at=datetime.now(tz=UTC),
        finished_at=None,
        kind=CommandKind.MULTICAST_UPDATE,
        source_kind=SourceKind.OPERATOR,
        source_subsystem=SourceSubsystem.MULTICAST_TAB,
        source_actor=display_name,
        client_ip=get_client_ip(),
        auth_source=get_auth_source(),
        target_set=tuple(body.node_ids),
        parameters={"targets": dict(body.targets), "mesh": body.mesh, "created_by": display_name},
        status=CommandStatus.PENDING,
        cancellation_contract=CancellationContract.SOFT_TICK,
        message=None,
    )
    handle = command_service.execute_command(command)
    if handle.initial_status is CommandStatus.FAILED:
        cmd = command_service.get_command(command.command_id)
        detail = (cmd.message or "").removeprefix("handler raised: ") if cmd is not None else ""
        raise ApiError(
            status=422,
            title="Update Not Started",
            detail=detail or "The update could not start",
            type_uri="urn:problem-type:multicast-not-started",
        )
    return envelope(MulticastUpdateActionResponse(update_id=str(handle.command_id), status="running"))


@router.post(
    "/pause", response_model=ApiResponse[MulticastUpdateActionResponse], dependencies=[min_role(Role.OPERATOR)]
)
async def pause_multicast_update(
    service: Any = Depends(get_mfota_update_service),
) -> ApiResponse[MulticastUpdateActionResponse]:
    """Pause: the step's broadcast stops sending, and no new apply is written."""
    try:
        return _action(service.pause())
    except CampaignError as exc:
        _raise(exc)


@router.post(
    "/resume", response_model=ApiResponse[MulticastUpdateActionResponse], dependencies=[min_role(Role.OPERATOR)]
)
async def resume_multicast_update(
    service: Any = Depends(get_mfota_update_service),
    mfota: Any = Depends(mfota_service_if_any),
) -> ApiResponse[MulticastUpdateActionResponse]:
    """Resume from where the update paused."""
    if mfota is not None:
        await mfota.read_ahead_resume()
    try:
        return _action(service.resume())
    except CampaignError as exc:
        _raise(exc)


@router.post(
    "/apply-now", response_model=ApiResponse[MulticastUpdateActionResponse], dependencies=[min_role(Role.OPERATOR)]
)
async def apply_multicast_update_now(
    service: Any = Depends(get_mfota_update_service),
) -> ApiResponse[MulticastUpdateActionResponse]:
    """End the current step's broadcast: the nodes that have staged apply, the rest are not updated."""
    try:
        return _action(service.apply_now())
    except CampaignError as exc:
        _raise(exc)


@router.post(
    "/cancel", response_model=ApiResponse[MulticastUpdateActionResponse], dependencies=[min_role(Role.OPERATOR)]
)
async def cancel_multicast_update(
    command_service: Any = Depends(get_command_service),
    service: Any = Depends(get_mfota_update_service),
) -> ApiResponse[MulticastUpdateActionResponse]:
    """End the update; the nodes it has not finished with are not updated."""
    update_id = service.active_update_id()
    if update_id is None:
        _raise(CampaignError("No update is running or paused"))
    # An update started in this process has a Command record; one restored after
    # a gateway restart has none, so the service is cancelled directly. (Ending
    # the update closes its command first, so the command service may report
    # nothing left to cancel when the update did end.)
    command_service.cancel(UUID(update_id))
    if service.active_update_id() == update_id:
        try:
            service.cancel()
        except CampaignError as exc:
            _raise(exc)
    return envelope(MulticastUpdateActionResponse(update_id=update_id, status="cancelled"))
