# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fleet-scale property read.

Mounted ahead of the node list router in ``routers/__init__.py``: the literal
path ``/properties`` has to be matched before ``/{node_id}``, or a request
for the fleet is served as a request for a node named "properties".
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from fastapi import APIRouter, Depends, Query

from src.api.authz.require import min_role
from src.api.dependencies import get_commands_manager, get_mesh_service, get_node_registry
from src.core.auth.roles import Role
from src.core.devices.schemas.fleet_properties import FleetPropertiesResponse
from src.core.devices.use_cases.queries.get_fleet_properties import build_fleet_properties, parse_selection
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from src.core.devices.use_cases.property_sync_manager import CommandsManager
    from src.infrastructure.store.store import Store
    from src.mesh.service import MeshService

router = APIRouter(tags=["Nodes"])


@router.get("/properties", response_model=ApiResponse[FleetPropertiesResponse], dependencies=[min_role(Role.VIEWER)])
async def get_fleet_properties(
    nodes: Optional[str] = Query(
        default=None,
        description=(
            "Comma-separated node IDs. Omit for every node. IDs that are not "
            "nodes on this gateway come back under `unknownNodes` rather than being "
            "silently dropped."
        ),
    ),
    fields: Optional[str] = Query(
        default=None,
        description=(
            "Comma-separated selection of feature sets (`<set>`) and/or individual "
            "properties (`<set>.<property>`). Omit for every property."
        ),
    ),
    store: Store = Depends(get_store),
    node_registry: Any = Depends(get_node_registry),
    commands_manager: CommandsManager = Depends(get_commands_manager),
    mesh_service: MeshService = Depends(get_mesh_service),
) -> ApiResponse[FleetPropertiesResponse]:
    """Read properties across many nodes in one request, with no mesh traffic.

    Serves the same values as the per-node `advanced/values` endpoint, judged
    the same way, for a selection of nodes and fields.
    """
    return envelope(
        build_fleet_properties(
            store,
            node_registry,
            commands_manager,
            nodes=parse_selection(nodes),
            fields=parse_selection(fields),
            poll_interval_sec=mesh_service.poll_interval_sec(),
        )
    )
