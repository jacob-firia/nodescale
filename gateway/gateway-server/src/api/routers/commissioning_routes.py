# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Commissioning API endpoints."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from fastapi import APIRouter, Depends, Query, Request

from src.api.authz import Role, min_role
from src.api.dependencies import (
    get_commands_manager,
    get_commissioning_service,
    get_commissioning_summary_contributions,
    get_gateway_service,
    get_node_registry,
)
from src.api.kind_filters import device_type_pattern
from src.composition.response_models import composed_response_model
from src.core.commissioning.use_cases.queries.get_commissioning_summary import (
    get_commissioning_summary_query,
)
from src.core.commissioning.use_cases.queries.get_node_checklist import get_node_checklist
from src.core.commissioning.use_cases.queries.list_discovered_nodes import (
    list_discovered_nodes_query,
)
from src.core.commissioning.use_cases.schemas import (
    CommissioningSummaryResponse,
    DiscoveredNode,
    NodeChecklistResponse,
)
from src.core.devices.node_queries import get_detached_sync_records
from src.core.devices.rules.device_classification import device_kind_discriminators
from src.core.devices.use_cases.queries.device_resolver import resolve_device
from src.core.devices.use_cases.queries.get_advanced_schema import get_advanced_schema, learned_set_views
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, PaginatedList, envelope
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from collections.abc import Iterable

    from src.core.commissioning.use_cases.services.commissioning_service import CommissioningService
    from src.infrastructure.store.store import Store


def _resolve_kind_filter(*, kind: Optional[str], legacy_device_type: Optional[str]) -> Optional[str]:
    """Fold the open ``kind`` query param onto the legacy ``device_type`` filter.

    ``kind`` is validated at runtime against the ROLES-backed device-kind registry
    (``device_classification.device_kind_discriminators``) — NOT
    by a closed OpenAPI regex — so a pack-contributed kind reaches the API without
    a core edit. An unknown value raises 422 naming the valid kinds. When supplied,
    ``kind`` supersedes the deprecated, regex-patterned ``device_type`` param.
    """
    if kind is None:
        return legacy_device_type
    valid = set(device_kind_discriminators())
    if kind not in valid:
        raise ApiError(
            status=422,
            title="Unprocessable Entity",
            detail=f"Unknown kind '{kind}'. Valid device kinds: {', '.join(sorted(valid))}.",
            type_uri="urn:problem-type:invalid-kind",
        )
    return kind


def build_commissioning_router(packs: Iterable[Any] = ()) -> APIRouter:
    """The commissioning routes, answering with the models the packs extend.

    The discovered-node list's items are the model the packs give the
    ``discovered_node`` slot of ``PackRegistration.response_models``, or the
    core's. The summary answers with the model they give the
    ``commissioning_summary`` slot, or the core's, and carries what their
    ``commissioning_summary_contributions`` add.
    """
    node_model = composed_response_model(packs, "discovered_node", DiscoveredNode)
    summary_model = composed_response_model(packs, "commissioning_summary", CommissioningSummaryResponse)
    # The registered kinds are known now, at the composition root.
    legacy_type_pattern = device_type_pattern()
    router = APIRouter(prefix="/api/v1/commissioning", tags=["Commissioning"])

    @router.get(
        "/discovered-nodes",
        response_model=ApiResponse[PaginatedList[node_model]],  # type: ignore[valid-type]
        dependencies=[min_role(Role.VIEWER)],
    )
    async def get_discovered_nodes(
        limit: int = Query(default=25, ge=1, le=500, description="Items per page"),
        offset: int = Query(default=0, ge=0, description="Pagination offset"),
        sort: Optional[str] = Query(
            default="last_seen",
            pattern="^(last_seen|rssi|mac_address)$",
            description="Sort field",
        ),
        order: Optional[str] = Query(
            default="desc",
            pattern="^(asc|desc)$",
            description="Sort order",
        ),
        kind: Optional[str] = Query(
            default=None,
            description=(
                "Filter by registry-owned device kind (open string, backed by "
                "features_desc.py ROLES via the device-kind registry). Validated at "
                "runtime, not by a closed pattern; unknown values return 422."
            ),
        ),
        gateway_service: Any = Depends(get_gateway_service),
        node_registry: Any = Depends(get_node_registry),
        store: Store = Depends(get_store),
    ) -> ApiResponse[PaginatedList[DiscoveredNode]]:
        """Get paginated list of discovered but uncommissioned nodes."""
        effective_type = _resolve_kind_filter(kind=kind, legacy_device_type=None)
        return envelope(
            list_discovered_nodes_query(
                gateway_service=gateway_service,
                store=store,
                node_registry=node_registry,
                device_type=effective_type,
                sort=sort or "last_seen",
                order=order or "desc",
                limit=limit,
                offset=offset,
                item_model=node_model,
            )
        )

    @router.get(
        "/summary",
        response_model=ApiResponse[summary_model],  # type: ignore[valid-type]
        dependencies=[min_role(Role.VIEWER)],
    )
    async def get_commissioning_summary(
        device_type: Optional[str] = Query(
            default=None,
            pattern=legacy_type_pattern,
            deprecated=True,
            description="DEPRECATED: prefer the open `kind` param. Filter summary counts by inferred device type.",
        ),
        kind: Optional[str] = Query(
            default=None,
            description=(
                "Filter summary counts by registry-owned device kind (open string, "
                "backed by features_desc.py ROLES via the device-kind registry). "
                "Validated at runtime, not by a closed pattern; unknown values return "
                "422. Supersedes the deprecated `device_type` param when both are given."
            ),
        ),
        commissioning_service: CommissioningService = Depends(get_commissioning_service),
        gateway_service: Any = Depends(get_gateway_service),
        node_registry: Any = Depends(get_node_registry),
        store: Store = Depends(get_store),
        contributions: tuple[Any, ...] = Depends(get_commissioning_summary_contributions),
    ) -> ApiResponse[CommissioningSummaryResponse]:
        """Get commissioning summary statistics.

        Returns counts for pending, commissioned, and discovered devices,
        plus a list of recently commissioned nodes and what the packs add.
        """
        effective_type = _resolve_kind_filter(kind=kind, legacy_device_type=device_type)
        return envelope(
            get_commissioning_summary_query(
                device_type=effective_type,
                gateway_service=gateway_service,
                store=store,
                commissioning_service=commissioning_service,
                node_registry=node_registry,
                response_model=summary_model,
                contributions=contributions,
            )
        )

    @router.get(
        "/{node_id}/checklist",
        response_model=ApiResponse[NodeChecklistResponse],
        dependencies=[min_role(Role.VIEWER)],
    )
    async def get_commissioning_checklist(
        node_id: str,
        request: Request,
        store: Store = Depends(get_store),
        node_registry: Any = Depends(get_node_registry),
        commands_manager: Any = Depends(get_commands_manager),
    ) -> ApiResponse[NodeChecklistResponse]:
        """What a node still needs before it is in service: a chosen name, and each setting its spec marks
        ``commission`` written and synced. The console, dashboards and agents all read this one list.
        """
        resolved = resolve_device(node_id, store, node_registry=node_registry, commands_manager=commands_manager)
        if not resolved:
            raise ApiError(
                status=404,
                title="Not Found",
                detail=f"Node {node_id} not found",
                type_uri="urn:problem-type:node-not-found",
            )
        learned = learned_set_views(getattr(request.app.state, "learned_schema_service", None), resolved)
        schema = get_advanced_schema(resolved, node_id, learned)
        return envelope(get_node_checklist(resolved, schema, get_detached_sync_records(store, node_id)))

    return router
