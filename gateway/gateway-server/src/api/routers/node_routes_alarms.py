# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node alarm-related endpoints."""

from __future__ import annotations

import logging
from typing import Any, Optional, cast

from fastapi import APIRouter, Depends, Query

from src.api.authz.require import min_role
from src.api.dependencies import (
    get_alarm_config_cache,
    get_alarm_registry,
    get_mesh_service,
    get_node_registry,
    get_temp_trends_registry,
)
from src.api.schemas import (  # noqa: TC001 — FastAPI needs these at runtime for body parsing
    NodeAcknowledgeAllRequest,
    NodeAcknowledgeRequest,
)
from src.core.alarms.use_cases.commands.acknowledge_alarm import acknowledge_alarm as acknowledge_alarm_fn
from src.core.alarms.use_cases.commands.acknowledge_all_alarms import (
    acknowledge_all_alarms as acknowledge_all_alarms_fn,
)
from src.core.alarms.use_cases.commands.clear_rtn_alarms import clear_rtn_alarms as clear_rtn_alarms_fn
from src.core.alarms.use_cases.queries.get_node_alarm_history import (
    get_node_alarm_history as get_node_alarm_history_fn,
)
from src.core.alarms.use_cases.queries.get_node_alarms import get_node_alarms as get_node_alarms_query
from src.core.alarms.use_cases.queries.get_node_history import get_node_history as get_node_history_query
from src.core.alarms.use_cases.schemas.alarm_detail_model import alarm_history_response_model
from src.core.alarms.use_cases.schemas.alarm_responses import (
    AlarmHistoryResponse,
    AlarmStateResponse,
)
from src.core.alarms.use_cases.schemas.history_responses import NodeHistoryResponse
from src.core.auth.roles import Role
from src.core.devices.node_queries import get_config
from src.core.devices.schemas.responses import (
    NodeAcknowledgeAllResponse,
    NodeAcknowledgeResponse,
    NodeClearRTNResponse,
)
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.store.dependencies import get_store

log = logging.getLogger(__name__)

router = APIRouter()


def build_node_alarm_history_router() -> APIRouter:
    """``GET /{node_id}/alarm-history``, whose rows are the product's alarm detail model.

    The model is the ``alarm_detail`` slot's, so the route is built at the
    composition root once the packs are installed, and mounted under the
    nodes prefix; the rest of the node alarm routes are on ``router``.
    """
    history_router = APIRouter()
    # Parametrized at runtime with the composed model, which a type checker cannot see.
    response_model = cast("Any", ApiResponse)[alarm_history_response_model()]

    @history_router.get(
        "/{node_id}/alarm-history",
        response_model=response_model,
        dependencies=[min_role(Role.VIEWER)],
    )
    async def get_node_alarm_history(
        node_id: str,
        limit: int = Query(default=50, ge=1, le=50000, description="Maximum events to return"),
        offset: int = Query(default=0, ge=0, description="Number of events to skip"),
        status: Optional[str] = Query(
            default=None, pattern="^(active|rtn|acknowledged)$", description="Filter by status"
        ),
        sort: Optional[str] = Query(default="timestamp", description="Sort field (timestamp, sensor, status)"),
        order: Optional[str] = Query(default="desc", pattern="^(asc|desc)$", description="Sort direction"),
        alarm_registry: Any = Depends(get_alarm_registry),
        config_cache: Any = Depends(get_alarm_config_cache),
        store: Any = Depends(get_store),
        node_registry: Any = Depends(get_node_registry),
    ) -> ApiResponse[AlarmHistoryResponse]:
        """Get paginated alarm history for a specific node."""
        cfg = get_config(store, node_id)
        if not cfg:
            raise ApiError(
                status=404,
                title="Not Found",
                detail=f"Node '{node_id}' not found",
                type_uri="urn:problem-type:node-not-found",
            )
        return envelope(
            get_node_alarm_history_fn(
                node_id,
                cfg.device_id,
                cfg.name,
                alarm_registry,
                config_cache,
                node_registry,
                limit=limit,
                offset=offset,
                status_filter=status,
                sort=sort or "timestamp",
                order=order or "desc",
            )
        )

    return history_router


@router.get(
    "/{node_id}/history", response_model=ApiResponse[NodeHistoryResponse], dependencies=[min_role(Role.VIEWER)]
)
async def get_node_history(
    node_id: str,
    alarm_registry: Any = Depends(get_alarm_registry),
    store: Any = Depends(get_store),
    temp_trends_registry: Any = Depends(get_temp_trends_registry),
) -> ApiResponse[NodeHistoryResponse]:
    """Get complete history (temperature reports + alarm history) for a node."""
    cfg = get_config(store, node_id)
    if not cfg:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node '{node_id}' not found",
            type_uri="urn:problem-type:node-not-found",
        )
    return envelope(get_node_history_query(cfg.device_id, node_id, alarm_registry, temp_trends_registry))


@router.get(
    "/{node_id}/alarms", response_model=ApiResponse[AlarmStateResponse], dependencies=[min_role(Role.VIEWER)]
)
async def get_node_alarms(
    node_id: str,
    alarm_registry: Any = Depends(get_alarm_registry),
    store: Any = Depends(get_store),
) -> ApiResponse[AlarmStateResponse]:
    """Get active alarms for a specific node."""
    cfg = get_config(store, node_id)
    if not cfg:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node {node_id} not found",
            type_uri="urn:problem-type:node-not-found",
        )
    return envelope(get_node_alarms_query(node_id, alarm_registry))


@router.post(
    "/{node_id}/acknowledge",
    response_model=ApiResponse[NodeAcknowledgeResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def acknowledge_alarm_endpoint(
    node_id: str,
    body: NodeAcknowledgeRequest,
    alarm_registry: Any = Depends(get_alarm_registry),
    mesh_service: Any = Depends(get_mesh_service),
    store: Any = Depends(get_store),
) -> ApiResponse[NodeAcknowledgeResponse]:
    """Acknowledge specific alarms for a node."""
    result = acknowledge_alarm_fn(
        alarm_registry,
        mesh_service,
        store,
        node_id,
        body.alarm_ids,
        body.user_id,
    )
    return envelope(
        NodeAcknowledgeResponse(
            status=result.status,
            acknowledged_count=result.acknowledged_count,
            failed_ids=result.failed_ids,
        )
    )


@router.post(
    "/{node_id}/acknowledge-all",
    response_model=ApiResponse[NodeAcknowledgeAllResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def acknowledge_all_alarms_endpoint(
    node_id: str,
    body: NodeAcknowledgeAllRequest,
    alarm_registry: Any = Depends(get_alarm_registry),
    mesh_service: Any = Depends(get_mesh_service),
    store: Any = Depends(get_store),
) -> ApiResponse[NodeAcknowledgeAllResponse]:
    """Acknowledge all active alarms for a node."""
    result = acknowledge_all_alarms_fn(
        alarm_registry,
        mesh_service,
        store,
        node_id,
        body.user_id,
    )
    return envelope(
        NodeAcknowledgeAllResponse(
            acknowledged_count=result.acknowledged_count,
            node_id=result.node_id,
            new_status=result.new_status,
            alarm_counts=result.alarm_counts.model_dump(),
        )
    )


@router.post(
    "/{node_id}/clear-rtn",
    response_model=ApiResponse[NodeClearRTNResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def clear_rtn_alarms_endpoint(
    node_id: str,
    alarm_registry: Any = Depends(get_alarm_registry),
) -> ApiResponse[NodeClearRTNResponse]:
    """Clear returned-to-normal (RTN) alarms for a node."""
    result = clear_rtn_alarms_fn(alarm_registry, node_id)
    return envelope(
        NodeClearRTNResponse(
            cleared_count=result.cleared_count,
            node_id=result.node_id,
            new_status=result.new_status,
            alarm_counts=result.alarm_counts.model_dump(),
        )
    )
