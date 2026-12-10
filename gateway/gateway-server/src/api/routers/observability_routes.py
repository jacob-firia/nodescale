# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Observability API endpoints for CoAP traffic logs and mesh metrics."""

import logging
from dataclasses import asdict

from fastapi import APIRouter, Depends, Query

from src.api.authz.require import min_role
from src.api.dependencies import (
    get_mesh_trend_service,
    get_observability_service,
)
from src.api.schemas.observability.observability_schemas import (
    MeshStatsEntry,
    MeshStatsResponse,
    MeshTrendGapSchema,
    MeshTrendNodeRowSchema,
    MeshTrendPointSchema,
    MeshTrendsResponse,
    TrafficLogEntry,
    TrafficLogsResponse,
)
from src.core.auth.roles import Role
from src.core.observability.constants import (
    DEFAULT_STATS_LIMIT,
    MAX_STATS_LIMIT,
)
from src.core.observability.use_cases.mesh_trend_service import MeshTrendService
from src.core.observability.use_cases.mesh_trends import RANGE_SPECS
from src.core.observability.use_cases.observability_service import LogQueryParams, ObservabilityService
from src.infrastructure.response.envelope import ApiResponse, envelope

log = logging.getLogger(__name__)

# Every route here is a read, so a viewer may call any of them.
router = APIRouter(prefix="/api/v1/observability", tags=["Observability"], dependencies=[min_role(Role.VIEWER)])


@router.get("/traffic", response_model=ApiResponse[TrafficLogsResponse])
async def get_traffic_logs(
    limit: int | None = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    log_type: str | None = Query(default=None),
    uri: str | None = Query(default=None),
    since: str | None = Query(default=None),
    order: str = Query(default="desc"),
    service: ObservabilityService = Depends(get_observability_service),
) -> ApiResponse[TrafficLogsResponse]:
    """Get CoAP traffic logs with pagination and filtering."""
    params = LogQueryParams(
        limit=limit,
        offset=offset,
        log_type=log_type,
        uri=uri,
        since=since,
        order=order,
    )

    result = service.query_traffic_logs(params)

    return envelope(
        TrafficLogsResponse(
            logs=[TrafficLogEntry(**entry) for entry in result.logs],
            total_count=result.total_count,
            has_more=result.has_more,
        )
    )


@router.get("/stats", response_model=ApiResponse[MeshStatsResponse])
async def get_mesh_stats(
    limit: int = Query(default=DEFAULT_STATS_LIMIT, ge=1, le=MAX_STATS_LIMIT),
    offset: int = Query(default=0, ge=0),
    sort: str = Query(default="timestamp"),  # noqa: ARG001
    order: str = Query(default="desc"),
    service: ObservabilityService = Depends(get_observability_service),
) -> ApiResponse[MeshStatsResponse]:
    """Get mesh performance metrics with pagination."""
    params = LogQueryParams(limit=limit, offset=offset, order=order)
    result = service.query_mesh_stats(params)

    return envelope(
        MeshStatsResponse(
            stats=[MeshStatsEntry(**entry) for entry in result.logs],
            total_count=result.total_count,
            has_more=result.has_more,
        )
    )


@router.get("/mesh-trends", response_model=ApiResponse[MeshTrendsResponse])
async def get_mesh_trends(
    # Aliased rather than named `range`: the wire name is what the page sends,
    # but shadowing the builtin inside the handler is not worth it.
    range_key: str = Query(default="3h", alias="range", description=f"One of {', '.join(RANGE_SPECS)}"),
    mesh: str = Query(description="The mesh, by its radio's id (subghz or 2p4ghz)"),
    service: MeshTrendService = Depends(get_mesh_trend_service),
) -> ApiResponse[MeshTrendsResponse]:
    """One mesh's trendlines for one range, plus how they were measured.

    The 3 h range is served from memory at per-poll detail; 24 h and 7 d are
    served from the ten-minute rollups that survive a restart. The response says
    which, because a chart that silently switches resolution while keeping the
    same axis is telling the reader the world got calmer.

    An unrecognised range answers the default rather than 422: it means a stale
    bookmark or a page bug, and neither is something the person holding the
    tablet can act on.
    """
    trends = service.query(range_key, mesh)

    return envelope(
        MeshTrendsResponse(
            mesh=mesh,
            range=trends.range_key,
            resolution=trends.resolution,
            resolution_note=trends.resolution_note,
            since=trends.since,
            # asdict, not vars: the core types are slotted dataclasses and have
            # no __dict__ at all.
            points=[MeshTrendPointSchema(**asdict(p)) for p in trends.points],
            nodes=[MeshTrendNodeRowSchema(**asdict(n)) for n in trends.nodes],
            gaps=[MeshTrendGapSchema(**asdict(g)) for g in trends.gaps],
        )
    )
