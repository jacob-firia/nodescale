# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Multicast FOTA API routes (``/api/v1/firmware/multicast``).

A campaign is a MULTICAST_FOTA command: starting one goes through the
CommandService, as every command does, and stopping it cancels that command. Pause,
resume and the reads go to the campaign service directly, as a rollout's do.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any, NoReturn
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query

from src.api.authz.require import min_role, require_role
from src.api.dependencies import get_command_service, get_mfota_service, mfota_service_if_any
from src.api.dependencies.wisun_deps import refuse_while_renaming
from src.api.schemas.multicast_requests import StartMulticastRequest, StopMulticastRequest  # noqa: TC001 — body parsing
from src.core.auth.roles import Role
from src.core.devices.use_cases.commands.command import Command
from src.core.mfota.schemas import (
    MulticastActionResponse,
    MulticastCandidatesResponse,
    MulticastNode,
    MulticastStatusResponse,
)
from src.core.mfota.use_cases.campaign_service import CampaignConflictError, CampaignError
from src.core.observability.use_cases.event_kind import CancellationContract, CommandKind, CommandStatus
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope

log = logging.getLogger(__name__)

router = APIRouter(prefix="/multicast")


def _raise(exc: CampaignError) -> NoReturn:
    if isinstance(exc, CampaignConflictError):
        raise ApiError(
            status=409, title="Conflict", detail=str(exc), type_uri="urn:problem-type:multicast-conflict"
        ) from exc
    raise ApiError(
        status=400, title="Bad Request", detail=str(exc), type_uri="urn:problem-type:multicast-invalid"
    ) from exc


def _action(campaign: Any) -> ApiResponse[MulticastActionResponse]:
    return envelope(MulticastActionResponse(campaign_id=campaign.campaign_id, status=campaign.status.value))


@router.get("", response_model=ApiResponse[MulticastStatusResponse], dependencies=[min_role(Role.VIEWER)])
async def get_multicast_status(service: Any = Depends(get_mfota_service)) -> ApiResponse[MulticastStatusResponse]:
    """The latest campaign, with its progress, or null when none has run."""
    return envelope(MulticastStatusResponse(campaign=await service.status()))


@router.get("/devices", response_model=ApiResponse[list[MulticastNode]], dependencies=[min_role(Role.VIEWER)])
async def get_multicast_devices(service: Any = Depends(get_mfota_service)) -> ApiResponse[list[MulticastNode]]:
    """Per-node progress for the latest campaign's enrolled nodes."""
    return envelope(await service.devices())


@router.get(
    "/candidates", response_model=ApiResponse[MulticastCandidatesResponse], dependencies=[min_role(Role.VIEWER)]
)
async def get_multicast_candidates(
    processor: str = Query(..., description="What the image is for: an image target's id, or app (a bundle)"),
    version: str = Query(..., description="Library version, e.g. 7.1, or a bundle's envsensor@0.3.0"),
    mesh: str | None = Query(None, description="Mesh the campaign would send on; default the Wi-SUN mesh"),
    service: Any = Depends(get_mfota_service),
) -> ApiResponse[MulticastCandidatesResponse]:
    """Every commissioned node, with whether a campaign for this image on this mesh enrolls it by default."""
    try:
        return envelope(service.candidates(processor, version, mesh))
    except CampaignError as exc:
        _raise(exc)


@router.post(
    "/start",
    response_model=ApiResponse[MulticastActionResponse],
    status_code=201,
    dependencies=[min_role(Role.OPERATOR), Depends(refuse_while_renaming("a multicast firmware broadcast"))],
)
async def start_multicast(
    body: StartMulticastRequest,
    command_service: Any = Depends(get_command_service),
    user: dict[str, Any] = Depends(require_role(Role.OPERATOR)),
    mfota: Any = Depends(mfota_service_if_any),
) -> ApiResponse[MulticastActionResponse]:
    """Enroll the chosen nodes and start broadcasting the image."""
    from src.infrastructure.server.request_context import get_auth_source, get_client_ip

    if mfota is not None:
        # The command starts the campaign synchronously; its image is read here, off the event loop.
        await mfota.read_ahead({body.processor: body.version})

    display_name = user.get("display_name", user["username"])
    command = Command(
        command_id=uuid4(),
        created_at=datetime.now(tz=UTC),
        finished_at=None,
        kind=CommandKind.MULTICAST_FOTA,
        source_kind=SourceKind.OPERATOR,
        source_subsystem=SourceSubsystem.MULTICAST_TAB,
        source_actor=display_name,
        client_ip=get_client_ip(),
        auth_source=get_auth_source(),
        target_set=tuple(body.node_ids),
        parameters={
            "processor": body.processor,
            "version": body.version,
            "mesh": body.mesh,
            "rate_pps": body.rate_pps,
            "frag_size": body.frag_size,
            "parity": body.parity,
            "created_by": display_name,
        },
        status=CommandStatus.PENDING,
        cancellation_contract=CancellationContract.SOFT_TICK,
        message=None,
    )
    handle = command_service.execute_command(command)
    if handle.initial_status is CommandStatus.FAILED:
        # The command service caught the service's refusal and recorded it on the command.
        cmd = command_service.get_command(command.command_id)
        detail = (cmd.message or "").removeprefix("handler raised: ") if cmd is not None else ""
        raise ApiError(
            status=422,
            title="Campaign Not Started",
            detail=detail or "The campaign could not start",
            type_uri="urn:problem-type:multicast-not-started",
        )
    return envelope(MulticastActionResponse(campaign_id=str(handle.command_id), status="running"))


@router.post("/pause", response_model=ApiResponse[MulticastActionResponse], dependencies=[min_role(Role.OPERATOR)])
async def pause_multicast(service: Any = Depends(get_mfota_service)) -> ApiResponse[MulticastActionResponse]:
    """Stop sending; nodes keep what they hold and stay enrolled."""
    try:
        return _action(service.pause())
    except CampaignError as exc:
        _raise(exc)


@router.post("/resume", response_model=ApiResponse[MulticastActionResponse], dependencies=[min_role(Role.OPERATOR)])
async def resume_multicast(service: Any = Depends(get_mfota_service)) -> ApiResponse[MulticastActionResponse]:
    """Resume sending from where the campaign paused."""
    await service.read_ahead_resume()
    try:
        return _action(service.resume())
    except CampaignError as exc:
        _raise(exc)


@router.post("/stop", response_model=ApiResponse[MulticastActionResponse], dependencies=[min_role(Role.OPERATOR)])
async def stop_multicast(
    body: StopMulticastRequest,
    command_service: Any = Depends(get_command_service),
    service: Any = Depends(get_mfota_service),
) -> ApiResponse[MulticastActionResponse]:
    """End the campaign and release its nodes to rollouts; optionally un-enroll them."""
    campaign_id = service.active_campaign_id()
    if campaign_id is None:
        _raise(CampaignError("No campaign is running or paused"))
    # A campaign started in this process has a Command record, and cancelling it
    # marks that record terminal too. One restored after a gateway restart has
    # none, so the service is stopped directly.
    result = command_service.cancel(UUID(campaign_id))
    if not result.cancelled:
        try:
            service.stop()
        except CampaignError as exc:
            _raise(exc)
    if body.unenroll:
        released = await service.unenroll()
        log.info("Multicast campaign %s: un-enrolled %d node(s)", campaign_id, len(released))
    return envelope(MulticastActionResponse(campaign_id=campaign_id, status="stopped"))
