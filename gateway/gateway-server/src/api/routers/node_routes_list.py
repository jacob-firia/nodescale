# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node list and detail GET endpoints.

The node summary list, detail and temperature-trends reads, under
``/api/v1/nodes``. The per-device view-model endpoints are in
``device_view_model_routes.py`` under the ``/api/v1/devices`` prefix.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from fastapi import APIRouter, Depends, Query

from src.api.authz import Role, min_role
from src.api.dependencies import (
    get_alarm_registry,
    get_commands_manager,
    get_node_registry,
    get_temp_trends_registry,
)
from src.api.dependencies.device_note_deps import get_device_note_repo
from src.api.dependencies.read_model_deps import get_device_summary_service, get_setup_incomplete_fn
from src.api.kind_filters import kind_filter_params, read_kind_filters, role_filter_description
from src.core.devices.node_queries import get_commissioned, get_config, get_position_nv_view
from src.core.devices.schemas.device_note_schemas import NOTE_VISIBLE_CAP, DeviceNote
from src.core.devices.schemas.node import NodeDetail, NodeSummaryFlat
from src.core.devices.schemas.responses import TemperatureTrendsResponseFlat
from src.core.devices.use_cases.queries.get_node_detail import get_node_detail as get_node_detail_query
from src.core.devices.use_cases.queries.list_devices import AlarmCounts, ListDevicesQuery, list_devices
from src.core.shared.pagination import PageParams  # noqa: TC001 (FastAPI resolves the route signature at runtime)
from src.infrastructure.database import get_db
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, PaginatedList, envelope
from src.infrastructure.response.pagination import page_params_dependency
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.ports import DeviceNoteRepoPort
    from src.core.devices.use_cases.property_sync_manager import CommandsManager

router = APIRouter()


def _make_alarm_counts_fn(alarm_registry: AlarmRegistry | None) -> Any:
    """Create alarm count callback from AlarmRegistry.

    Returns a function (node_id) -> AlarmCounts that reads from the
    AlarmRegistry keyed by node_id. ``annunciated`` is the count the
    device's own page shows, so the list row agrees with it.
    """

    def _get_counts(node_id: str) -> AlarmCounts:
        if not alarm_registry:
            return AlarmCounts(0, 0, 0, 0)
        counts = alarm_registry.get_alarm_counts(node_id)
        return AlarmCounts(
            active_unacknowledged=counts.get("active_unacknowledged", 0),
            active_acknowledged=counts.get("active_acknowledged", 0),
            rtn=counts.get("rtn", 0),
            annunciated=counts.get("annunciated", 0),
        )

    return _get_counts


def build_node_list_router(
    summary_model: type[NodeSummaryFlat], detail_model: type[NodeDetail] = NodeDetail
) -> APIRouter:
    """Build ``GET /`` (the device list) and ``GET /{node_id}`` (one device's detail).

    The models differ by product: the core's ``NodeSummaryFlat`` and
    ``NodeDetail``, or the subclasses the product's packs give the
    ``node_summary`` and ``node_detail`` response slots, which declare
    the fields their feature sets fill. So the routes are built at the
    composition root (``src.app.create_app``) from the composed models, under
    the same ``/api/v1/nodes`` prefix and ``Nodes`` tag as the rest of
    the node routes, and a product serves and advertises only its own fields.
    The detail route is matched after the literal one-segment routes the
    nodes router mounts first (``/properties``, ``/topology``).
    """
    list_router = APIRouter()

    @list_router.get(
        "/",
        response_model=ApiResponse[PaginatedList[summary_model]],  # type: ignore[valid-type]
        dependencies=[min_role(Role.VIEWER)],
    )
    @kind_filter_params(before="role", device_type_after="role")
    async def get_nodes(
        params: PageParams = Depends(page_params_dependency),
        online: Optional[bool] = Query(default=None, description="Filter by online status"),
        commissioned: Optional[bool] = Query(
            default=None,
            alias="isCommissioned",
            description="Filter by commissioned status",
        ),
        node_status: Optional[str] = Query(
            default=None,
            alias="nodeStatus",
            description="Filter by node status (alarm, rtn, acknowledged, normal, offline)",
        ),
        search: Optional[str] = Query(
            default=None,
            description=(
                "Search by name, node ID, or MAC address. MAC separators are "
                "ignored, so 34:10:F4:… and 3410F4… both match."
            ),
        ),
        role: Optional[str] = Query(default=None, description=role_filter_description(contrast=True)),
        store: Any = Depends(get_store),
        alarm_registry: AlarmRegistry = Depends(get_alarm_registry),
        node_registry: NodeRegistry = Depends(get_node_registry),
        commands_manager: CommandsManager = Depends(get_commands_manager),
        summary_service: Any = Depends(get_device_summary_service),
        setup_incomplete: Any = Depends(get_setup_incomplete_fn),
        **kind_filter_values: Any,
    ) -> ApiResponse[PaginatedList[Any]]:
        """Get paginated node list with server-side filtering and sorting."""
        kind_filters = read_kind_filters(kind_filter_values)
        query = ListDevicesQuery(
            offset=params.offset,
            limit=params.limit,
            sort=params.sort or "name",
            order=params.order or "asc",
            online=online,
            commissioned=commissioned,
            node_status=node_status,
            search=search,
            kind_filters=kind_filters.kinds,
            role=role,
            device_type=kind_filters.device_type,
        )

        result = list_devices(
            store,
            query,
            # The maintained summaries when the read model is up, the from-scratch
            # build otherwise. Filtering, sorting, faceting and pagination are the
            # same code on both paths — only where the list comes from differs.
            summaries_fn=(summary_service.all_summaries if summary_service is not None else None),
            get_alarm_counts_fn=_make_alarm_counts_fn(alarm_registry),
            node_registry=node_registry,
            commands_manager=commands_manager,
            setup_incomplete_fn=setup_incomplete,
        )
        return envelope(
            PaginatedList.from_offset(
                items=result.items,
                total_count=result.total_count,
                offset=result.offset,
                limit=result.limit,
                filter_counts=result.filter_counts,
            )
        )

    @list_router.get(
        "/{node_id}",
        response_model=ApiResponse[detail_model],  # type: ignore[valid-type]
        dependencies=[min_role(Role.VIEWER)],
    )
    async def get_node_detail(
        node_id: str,
        store: Any = Depends(get_store),
        alarm_registry: AlarmRegistry = Depends(get_alarm_registry),
        db: Session = Depends(get_db),
        node_registry: NodeRegistry = Depends(get_node_registry),
        note_repo: DeviceNoteRepoPort = Depends(get_device_note_repo),
        setup_incomplete: Any = Depends(get_setup_incomplete_fn),
    ) -> ApiResponse[Any]:
        """Get detailed information for a specific node."""
        config = get_config(store, node_id)
        if not config:
            raise ApiError(
                status=404,
                title="Not Found",
                detail=f"Node '{node_id}' not found",
                type_uri="urn:problem-type:node-not-found",
            )

        return envelope(
            get_node_detail_query(
                config,
                node_registry.get(config.device_id),
                alarm_registry,
                db,
                position_nv=get_position_nv_view(store, node_id),
                commissioned=get_commissioned(store, node_id),
                notes=[
                    DeviceNote(id=n.id, body=n.body, author=n.author, created_at=n.created_at)
                    for n in note_repo.list_for_node(node_id, limit=NOTE_VISIBLE_CAP)
                ],
                setup_incomplete=setup_incomplete(node_id) if setup_incomplete else False,
                store=store,
            )
        )

    return list_router


@router.get(
    "/{node_id}/temperature-trends",
    response_model=ApiResponse[TemperatureTrendsResponseFlat],
    dependencies=[min_role(Role.VIEWER)],
)
async def get_node_temperature_trends(
    node_id: str,
    hours: int = Query(default=12, ge=1, le=168, description="Time range in hours"),
    store: Any = Depends(get_store),
    temp_trends_registry: Any = Depends(get_temp_trends_registry),
) -> ApiResponse[TemperatureTrendsResponseFlat]:
    """Get temperature trends for a specific node."""
    config = get_config(store, node_id)
    if not config:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node '{node_id}' not found",
            type_uri="urn:problem-type:node-not-found",
        )

    trends = temp_trends_registry.get_trends(config.device_id, hours)
    return envelope(TemperatureTrendsResponseFlat(trends=trends, period_hours=hours))
