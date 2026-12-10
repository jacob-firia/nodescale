# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node firmware CLI command endpoint."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends

from src.api.authz.require import min_role
from src.api.dependencies import get_mesh_service, get_sync_event_port
from src.api.schemas import SendCommandRequest  # noqa: TC001 — FastAPI needs this at runtime for body parsing
from src.core.auth.roles import Role
from src.core.devices.node_queries import get_config
from src.core.devices.schemas.cmd_schemas import SendCommandResponse
from src.core.devices.use_cases.commands.send_device_command import send_device_command as send_device_command_fn
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from src.core.observability.use_cases.sync_event_port import SyncEventPort
    from src.infrastructure.store.store import Store
    from src.mesh.service import MeshService

log = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/{node_id}/cmd", response_model=ApiResponse[SendCommandResponse], dependencies=[min_role(Role.OPERATOR)]
)
async def send_device_command(
    node_id: str,
    body: SendCommandRequest,
    store: Store = Depends(get_store),
    mesh_service: MeshService = Depends(get_mesh_service),
    sync_event_port: SyncEventPort = Depends(get_sync_event_port),
) -> ApiResponse[SendCommandResponse]:
    """Send a firmware CLI command to a device and return the text response."""
    # Operator attribution captured per-request by the auth/request middleware.
    # Read here and threaded to the use case so the raw CLI passthrough — which
    # is intentionally outside the unified command dispatch path — still records
    # who/from-where on its audit event.
    from src.infrastructure.server.request_context import (
        get_actor,
        get_auth_source,
        get_client_ip,
        get_request_id,
    )

    config = get_config(store, node_id)
    if not config:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node {node_id} not found",
            type_uri="urn:problem-type:node-not-found",
        )
    output, duration_ms = await send_device_command_fn(
        config.device_id,
        body.command,
        mesh_service,
        event_sink=sync_event_port,
        source_actor=get_actor(),
        client_ip=get_client_ip(),
        auth_source=get_auth_source(),
        request_id=get_request_id(),
    )
    return envelope(SendCommandResponse(output=output, duration_ms=duration_ms))
