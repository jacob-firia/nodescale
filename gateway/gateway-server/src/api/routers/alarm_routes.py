# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Alarm API endpoints."""

import logging
from typing import Any, Optional, cast

from fastapi import APIRouter, Depends, Query

from src.api.authz.require import min_role, require_role
from src.api.dependencies import (
    get_alarm_config_cache,
    get_alarm_registry,
    get_mesh_service,
    get_node_registry,
)
from src.api.kind_filters import kind_filter_params, read_kind_filters, role_filter_description
from src.core.alarms.use_cases.commands.acknowledge_alarm_global import acknowledge_alarm_global
from src.core.alarms.use_cases.queries.get_alarm_counts import get_alarm_counts as get_alarm_counts_uc
from src.core.alarms.use_cases.queries.get_alarms import get_alarms as get_alarms_uc
from src.core.alarms.use_cases.schemas.alarm_detail_model import alarm_detail_model
from src.core.alarms.use_cases.schemas.alarm_responses import AlarmDetail
from src.core.alarms.use_cases.schemas.alarm_schemas import AlarmCountsResponse
from src.core.auth.roles import Role
from src.core.shared.pagination import PageParams
from src.core.shared.schemas.camel_model import CamelModel
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, PaginatedList, envelope
from src.infrastructure.response.pagination import page_params_dependency
from src.infrastructure.store.dependencies import get_store

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/alarms", tags=["Alarms"])


class AcknowledgeAlarmResponse(CamelModel):
    """Response for acknowledging an alarm."""

    success: bool


def build_alarm_list_router() -> APIRouter:
    """``GET /api/v1/alarms`` and ``GET /api/v1/alarms/counts``, with a filter per flagged device kind.

    The kinds are the product's packs' (``kind_filter_params``), and the rows
    are the product's alarm detail model (the ``alarm_detail`` slot), so these
    two routes are built at the composition root once the packs are
    installed; the rest of the alarm routes are on ``router``.
    """
    list_router = APIRouter(prefix="/api/v1/alarms", tags=["Alarms"])
    # Parametrized at runtime with the composed model, which a type checker cannot see.
    page_model = cast("Any", ApiResponse)[cast("Any", PaginatedList)[alarm_detail_model()]]

    @list_router.get("", response_model=page_model, dependencies=[min_role(Role.VIEWER)])
    @kind_filter_params(before="role")
    async def get_alarms(
        params: PageParams = Depends(page_params_dependency),
        status: Optional[str] = Query(
            default=None,
            pattern="^(active|acknowledged|rtn|unacknowledged|all)$",
            description="Filter by status",
        ),
        node_id: Optional[str] = Query(default=None, alias="nodeId", description="Filter by node ID"),
        role: Optional[str] = Query(default=None, description=role_filter_description()),
        alarm_type: Optional[str] = Query(
            default=None,
            alias="type",
            description="Filter by alarm type (e.g. high_temperature, sensor_failure)",
        ),
        search: Optional[str] = Query(
            default=None,
            max_length=200,
            description="Search alarms by message or node name",
        ),
        store: Any = Depends(get_store),
        alarm_registry: Any = Depends(get_alarm_registry),
        config_cache: Any = Depends(get_alarm_config_cache),
        node_registry: Any = Depends(get_node_registry),
        **kind_filter_values: Any,
    ) -> ApiResponse[PaginatedList[AlarmDetail]]:
        """Get paginated alarm list with filtering and sorting.

        Args:
            params: Page-based pagination parameters (page, pageSize, sort, order).
            status: Filter by status (active/acknowledged/rtn).
            node_id: Filter by node ID.
            is<Kind>: One filter per flagged device kind: whether the device
                classifies as that kind.
            role: Filter by canonical capability role name, optionally negated with `!`.
            alarm_type: Filter by alarm type (e.g. high_temperature, sensor_failure).
            search: Search alarms by message or node name.
            store: Store for accessing node configs and node data.
            alarm_registry: AlarmRegistry for per-node alarm managers.
            config_cache: AlarmConfigCache for threshold enrichment.

        Returns:
            PaginatedList[AlarmDetail] with alarms, counts, and pagination.
        """
        response = get_alarms_uc(
            store,
            alarm_registry,
            config_cache,
            node_registry=node_registry,
            params=params,
            status=status,
            node_id=node_id,
            kind_filters=read_kind_filters(kind_filter_values).kinds,
            role=role,
            alarm_type=alarm_type,
            search=search,
        )
        return envelope(response)

    @list_router.get("/counts", response_model=ApiResponse[AlarmCountsResponse], dependencies=[min_role(Role.VIEWER)])
    @kind_filter_params(before="role")
    async def get_alarm_counts(
        node_id: Optional[str] = Query(default=None, alias="nodeId", description="Filter by node ID"),
        role: Optional[str] = Query(default=None, description=role_filter_description()),
        store: Any = Depends(get_store),
        alarm_registry: Any = Depends(get_alarm_registry),
        node_registry: Any = Depends(get_node_registry),
        **kind_filter_values: Any,
    ) -> ApiResponse[AlarmCountsResponse]:
        """Get aggregated alarm counts.

        Args:
            node_id: Filter by node ID.
            is<Kind>: One filter per flagged device kind: whether the device
                classifies as that kind.
            role: Filter by canonical capability role name, optionally negated with `!`.
            store: Store for accessing node configs and node data.
            alarm_registry: AlarmRegistry for per-node alarm managers.

        Returns:
            AlarmCountsResponse with counts by state.
        """
        response = get_alarm_counts_uc(
            store,
            alarm_registry,
            node_registry=node_registry,
            node_id=node_id,
            kind_filters=read_kind_filters(kind_filter_values).kinds,
            role=role,
        )
        return envelope(response)

    return list_router


@router.post("/{alarm_id}/acknowledge", response_model=ApiResponse[AcknowledgeAlarmResponse])
async def acknowledge_alarm(
    alarm_id: str,
    user: dict[str, Any] = Depends(require_role(Role.OPERATOR)),
    alarm_registry: Any = Depends(get_alarm_registry),
    mesh_service: Any = Depends(get_mesh_service),
    store: Any = Depends(get_store),
) -> ApiResponse[AcknowledgeAlarmResponse]:
    """Acknowledge an alarm by its UUID.

    The acknowledging user is derived from the authenticated session.

    Args:
        alarm_id: The alarm UUID.
        alarm_registry: AlarmRegistry for per-node alarm managers.
        mesh_service: MeshService for sending firmware ack.
        store: Store for looking up device config.
        user: Current authenticated user (from session).

    Returns:
        Success response if alarm was acknowledged.
    """
    display_name = user.get("display_name", user["username"])
    try:
        acknowledge_alarm_global(
            alarm_registry=alarm_registry,
            mesh_service=mesh_service,
            store=store,
            alarm_id=alarm_id,
            user_id=display_name,
        )
        log.info("Acknowledged alarm %s by %s", alarm_id, display_name)
        return envelope(AcknowledgeAlarmResponse(success=True))
    except ValueError as e:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=str(e),
            type_uri="urn:problem-type:alarm-not-found",
        ) from e
