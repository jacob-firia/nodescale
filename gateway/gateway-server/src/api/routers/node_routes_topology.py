# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Mesh topology endpoint: one mesh's border-router graph, placed on the map, with link readings."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Literal

from fastapi import APIRouter, Depends, Query

from src.api.authz.require import min_role
from src.api.dependencies import get_meshes, get_node_registry
from src.core.auth.roles import Role
from src.core.devices.schemas.topology_schemas import TopologyResponse
from src.core.devices.use_cases.queries.get_topology import build_topology_response
from src.core.gateway.use_cases.services.gateway_service import GatewayConfigService
from src.infrastructure.config import get_settings
from src.infrastructure.database import get_db
from src.infrastructure.errors import ApiError
from src.infrastructure.persistence.models.gateway_models import GatewaySettingsModel
from src.infrastructure.response import ApiResponse, envelope
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.core.devices.node_domain import NodeRegistry
    from src.infrastructure.store.store import Store

log = logging.getLogger(__name__)

router = APIRouter()


@router.get("/topology", response_model=ApiResponse[TopologyResponse], dependencies=[min_role(Role.VIEWER)])
async def get_topology(
    store: Store = Depends(get_store),
    meshes: Any = Depends(get_meshes),
    mesh: Literal["subghz", "2p4ghz"] | None = Query(
        None, description="The radio whose mesh to draw; the first mesh when left out"
    ),
    db: Session = Depends(get_db),
    node_registry: NodeRegistry = Depends(get_node_registry),
) -> ApiResponse[TopologyResponse]:
    """Get one mesh's topology: every node and link of its border router's graph, placed and banded.

    ``mesh`` names the radio; left out, the gateway's first mesh. One read of
    that border router's graph (its cached view — on Thread, the
    last sweep while it is fresh) joined with node positions and each
    node's signal to its mesh parent. ``nodes``/``edges`` carry the generic graph with
    link readings, a colour band and an age per link; ``links`` is the
    original one-line-per-node shape, derived from the same read.
    """
    settings = get_settings()
    settings_row = db.query(GatewaySettingsModel).first()
    defaults = GatewayConfigService.get_default_config(settings)
    cfg = GatewayConfigService.merge_with_defaults(
        settings_row.gateway_lat if settings_row else None,
        settings_row.gateway_lng if settings_row else None,
        settings_row.gateway_timezone if settings_row else None,
        settings_row.site_name if settings_row else None,
        defaults,
    )
    chosen = next((m for m in meshes if mesh is None or m.id == mesh), None)
    if chosen is None:
        raise ApiError(
            status=404,
            title="Mesh Not Found",
            detail=f"Radio '{mesh}' runs no mesh." if mesh else "This gateway runs no mesh.",
            type_uri="urn:problem-type:mesh-not-found",
        )
    graph = await chosen.adapter.get_topology("cached")
    technology = chosen.adapter.capabilities.technology
    return envelope(build_topology_response(graph, technology, store, node_registry, cfg.lat, cfg.lng))
