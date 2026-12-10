# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A device's links: which radio, on which mesh, it is reached through (``src/mesh/device_links.py``)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends

from src.api.authz.require import min_role
from src.api.dependencies import get_mesh_service, get_node_registry
from src.core.auth.roles import Role
from src.core.devices.node_queries import get_config
from src.core.devices.schemas.link_schemas import DeviceLinkView
from src.core.devices.use_cases.queries.get_device_links import get_device_links
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from src.mesh.service import MeshService

router = APIRouter()


@router.get(
    "/{node_id}/links", response_model=ApiResponse[list[DeviceLinkView]], dependencies=[min_role(Role.VIEWER)]
)
async def get_node_links(
    node_id: str,
    store: Any = Depends(get_store),
    mesh_service: MeshService = Depends(get_mesh_service),
    node_registry: Any = Depends(get_node_registry),
) -> ApiResponse[list[DeviceLinkView]]:
    """The device's links, the active one first: one per mesh and radio it has registered from."""
    config = get_config(store, node_id)
    if not config:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node {node_id} not found",
            type_uri="urn:problem-type:node-not-found",
        )
    node = node_registry.get(config.device_id)
    last_answer = node.connectivity.last_seen if node is not None else None
    return envelope(get_device_links(mesh_service.device_links(config.device_id), last_answer))
