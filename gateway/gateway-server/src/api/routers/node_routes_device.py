# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node device action endpoints."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends

from src.api.authz.require import min_role
from src.api.dependencies import (
    get_commands_manager,
    get_mesh_service,
    get_node_registry,
    get_node_service,
)
from src.api.dependencies.node_deps import get_device_commissioned_hooks
from src.api.schemas import (
    CommissionNodeRequest,
    IdentifyRequest,
    RebootRequest,
)
from src.composition.response_models import composed_response_model
from src.core.auth.roles import Role
from src.core.commissioning.use_cases.commands.commissioned_hooks import run_commissioned_hooks
from src.core.devices.exceptions import NodeNotFoundError
from src.core.devices.node_queries import get_config
from src.core.devices.schemas.responses import (
    CommissionNodeResponse,
    NodeIdentifyResponse,
    NodeRebootResponse,
    NodeResetMeshStatsResponse,
)
from src.core.devices.schemas.sync import PropertySyncStatusResponse
from src.core.devices.use_cases.commands.device_actions import identify_device, reboot_device
from src.core.devices.use_cases.commands.reset_mesh_stats import reset_mesh_stats_command
from src.core.devices.use_cases.queries.device_resolver import resolve_device
from src.core.devices.use_cases.queries.get_property_sync_status import build_property_sync_status
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.server.request_context import (
    get_actor,
    get_auth_source,
    get_client_ip,
    get_request_id,
)
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from collections.abc import Iterable

    from src.core.devices.use_cases.node_service import NodeService
    from src.core.devices.use_cases.property_sync_manager import CommandsManager
    from src.infrastructure.store.store import Store
    from src.mesh.service import MeshService

log = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/{node_id}/identify",
    response_model=ApiResponse[NodeIdentifyResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def identify_node(
    node_id: str,
    body: IdentifyRequest = IdentifyRequest(active=True),
    store: Store = Depends(get_store),
    mesh_service: MeshService = Depends(get_mesh_service),
) -> ApiResponse[NodeIdentifyResponse]:
    """Toggle identification mode on a node device."""
    log.info("Setting identification for node %s active=%s", node_id, body.active)
    success = identify_device(
        store,
        mesh_service,
        node_id,
        active=body.active,
        source_actor=get_actor(),
        client_ip=get_client_ip(),
        auth_source=get_auth_source(),
        request_id=get_request_id(),
    )

    if not success:
        raise ApiError(
            status=404,
            title="Not Found",
            detail="Node not found or does not support identification",
            type_uri="urn:problem-type:node-not-found",
        )

    action = "activated" if body.active else "deactivated"
    return envelope(
        NodeIdentifyResponse(
            status="success",
            message=f"Identification mode {action}",
            node_id=node_id,
            active=body.active,
        )
    )


@router.post(
    "/{node_id}/reboot", response_model=ApiResponse[NodeRebootResponse], dependencies=[min_role(Role.OPERATOR)]
)
async def reboot_node(
    node_id: str,
    body: RebootRequest = RebootRequest(),
    store: Store = Depends(get_store),
    mesh_service: MeshService = Depends(get_mesh_service),
) -> ApiResponse[NodeRebootResponse]:
    """Schedule a remote reboot of both of the node's SoCs."""
    log.info(
        "Scheduling reboot for node %s delay=%ds",
        node_id,
        body.delay_seconds,
    )
    success = reboot_device(
        store,
        mesh_service,
        node_id,
        body.delay_seconds,
        source_actor=get_actor(),
        client_ip=get_client_ip(),
        auth_source=get_auth_source(),
        request_id=get_request_id(),
    )

    if not success:
        raise ApiError(
            status=404,
            title="Not Found",
            detail="Node not found or device is offline",
            type_uri="urn:problem-type:node-not-found",
        )

    return envelope(
        NodeRebootResponse(
            status="success",
            message=f"Reboot scheduled in {body.delay_seconds} s",
            node_id=node_id,
            delay_seconds=body.delay_seconds,
        )
    )


@router.post(
    "/{node_id}/reset-mesh-stats",
    response_model=ApiResponse[NodeResetMeshStatsResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def reset_mesh_stats_endpoint(
    node_id: str,
    store: Store = Depends(get_store),
    mesh_service: MeshService = Depends(get_mesh_service),
) -> ApiResponse[NodeResetMeshStatsResponse]:
    """Reset mesh polling statistics for a node."""
    config = get_config(store, node_id)
    if not config:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node '{node_id}' not found",
            type_uri="urn:problem-type:node-not-found",
        )
    reset_mesh_stats_command(node_id, config.device_id, mesh_service)
    return envelope(
        NodeResetMeshStatsResponse(
            status="success", node_id=node_id, message="Mesh statistics reset successfully"
        )
    )


@router.get(
    "/{node_id}/properties/sync",
    response_model=ApiResponse[PropertySyncStatusResponse],
    dependencies=[min_role(Role.VIEWER)],
)
async def get_property_sync_status(
    node_id: str,
    store: Store = Depends(get_store),
    node_registry: Any = Depends(get_node_registry),
    commands_manager: CommandsManager = Depends(get_commands_manager),
    mesh_service: Any = Depends(get_mesh_service),
) -> ApiResponse[PropertySyncStatusResponse]:
    """Get sync status for all pending/sent properties on a node."""
    resolved = resolve_device(node_id, store, node_registry=node_registry, commands_manager=commands_manager)
    if not resolved:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node {node_id} not found",
            type_uri="urn:problem-type:node-not-found",
        )
    return envelope(
        build_property_sync_status(
            node_id,
            resolved,
            poll_interval_sec=mesh_service.poll_interval_sec(),
        )
    )


def build_commission_router(packs: Iterable[Any] = ()) -> APIRouter:
    """POST /{node_id}/commission, taking the product's commissioning request.

    The body is the model the packs give the ``commission_node`` slot of
    ``PackRegistration.response_models``, or the core's
    ``CommissionNodeRequest``. Mounted under ``/api/v1/nodes``.
    """
    request_model = composed_response_model(packs, "commission_node", CommissionNodeRequest)
    commission_router = APIRouter()

    async def commission_node(
        node_id: str,
        body: CommissionNodeRequest,
        node_service: NodeService = Depends(get_node_service),
        commissioned_hooks: Any = Depends(get_device_commissioned_hooks),
    ) -> ApiResponse[CommissionNodeResponse]:
        """Commission a node, marking commissioning as complete.

        This is the final step in the commissioning wizard. Writes
        ``node.commissioned=True`` to the device and optionally updates the device
        name and position. Then each pack's commissioned hook runs.
        """
        try:
            commissioned_at = node_service.commission_node_complete(
                node_id=node_id,
                commissioned_by=body.user_id or "web-user",
                device_name=body.device_name,
                # What the pack's model adds to the core's request.
                readings=body.model_dump(by_alias=False, exclude=set(CommissionNodeRequest.model_fields)),
            )
            run_commissioned_hooks(commissioned_hooks, node_id, commissioned_at)
            return envelope(
                CommissionNodeResponse(
                    node_id=node_id, commissioned_at=commissioned_at, commissioned_by=body.user_id
                )
            )
        except NodeNotFoundError as err:
            raise ApiError(
                status=404,
                title="Not Found",
                detail=f"Node {node_id} not found",
                type_uri="urn:problem-type:node-not-found",
            ) from err

    # The body is the composed model. Set on the annotation itself: this
    # module's annotations are postponed strings, which FastAPI resolves from
    # the module's globals, where the composed model is not.
    commission_node.__annotations__["body"] = request_model
    commission_router.add_api_route(
        "/{node_id}/commission",
        commission_node,
        methods=["POST"],
        response_model=ApiResponse[CommissionNodeResponse],
        dependencies=[min_role(Role.OPERATOR)],
    )
    return commission_router
