# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Monitoring API endpoints."""

from collections.abc import Iterable
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query

from src.api.authz import Role, min_role
from src.api.dependencies import (
    get_dashboard_contributions,
    get_field_summary_window,
    get_monitoring_service,
)
from src.api.dependencies.read_model_deps import get_fleet_aggregate_service
from src.api.kind_filters import kind_filter_params, read_kind_filters, role_filter_description
from src.composition.response_models import composed_response_model
from src.core.devices.rules.device_classification import device_kind_discriminators, role_for_kind
from src.core.devices.schemas.monitoring_responses import (
    DashboardStatsResponse,
)
from src.core.devices.schemas.monitoring_schemas import (
    MonitoringTemperatureTrendsResponse,
)
from src.core.devices.use_cases.monitoring_service import MonitoringService
from src.core.devices.use_cases.queries.get_dashboard_stats import get_dashboard_stats_query
from src.core.devices.use_cases.queries.get_temperature_trends import (
    get_temperature_trends_query,
)
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope

router = APIRouter(prefix="/api/v1/monitoring", tags=["Monitoring"])


def _ensure_valid_kind(kind: Optional[str]) -> None:
    """Validate an open ``kind`` query param against the ROLES-backed device-kind
    registry (``device_classification.device_kind_discriminators``).

    Unknown values raise 422 naming the valid kinds. No closed OpenAPI pattern is
    used, so a pack-contributed kind reaches the API without a core edit.
    """
    if kind is None:
        return
    valid = set(device_kind_discriminators())
    if kind not in valid:
        raise ApiError(
            status=422,
            title="Unprocessable Entity",
            detail=f"Unknown kind '{kind}'. Valid device kinds: {', '.join(sorted(valid))}.",
            type_uri="urn:problem-type:invalid-kind",
        )


def build_dashboard_router(packs: Iterable[Any] = ()) -> APIRouter:
    """``GET /api/v1/monitoring/dashboard``, answering with the product's dashboard model.

    The model is the one the packs give the ``dashboard`` response model slot, or
    the core's ``DashboardStatsResponse``. It declares the fields the packs'
    dashboard contributions fill, so the schema names them for a product that
    has them and for no other.
    """
    response_model = composed_response_model(packs, "dashboard", DashboardStatsResponse)
    dashboard_router = APIRouter(prefix="/api/v1/monitoring", tags=["Monitoring"])

    @dashboard_router.get(
        "/dashboard",
        response_model=ApiResponse[response_model],  # type: ignore[valid-type]
        dependencies=[min_role(Role.VIEWER)],
    )
    @kind_filter_params(before="role")
    async def get_dashboard_stats(
        role: Optional[str] = Query(default=None, description=role_filter_description()),
        kind: Optional[str] = Query(
            default=None,
            description=(
                "Filter by registry-owned device kind (open string, backed by "
                "features_desc.py ROLES via the device-kind registry). Validated at "
                "runtime, not by a closed pattern; unknown values return 422. "
                "Takes precedence over `role` when both are supplied."
            ),
        ),
        monitoring_service: MonitoringService = Depends(get_monitoring_service),
        aggregates: Any = Depends(get_fleet_aggregate_service),
        contributions: tuple[Any, ...] = Depends(get_dashboard_contributions),
        **kind_filter_values: Any,
    ) -> ApiResponse[DashboardStatsResponse]:
        """Get dashboard statistics."""
        if kind is not None:
            # A kind is NOT a role name. A pack may name a kind and its role alike
            # or differently, so the validated kind has to be translated before it
            # can be used as a role filter. Assigning it directly is a silent wrong
            # answer, not an error: `role_matches(<kind>, ...)` simply finds
            # nothing for a kind whose role is named differently, and the dashboard
            # reports zero devices for a filter the user was told is valid.
            #
            # The two params differ in two further ways: `kind` rejects an unknown
            # value where `role` matches nothing, and `role` accepts `!` negation.
            _ensure_valid_kind(kind)
            role = role_for_kind(kind)

        # Counting the whole fleet, for the overview page's own tile, which polls
        # it. The query owns the memo key, so any other reader of these counts
        # shares this route's cached answer.
        return envelope(
            get_dashboard_stats_query(
                monitoring_service=monitoring_service,
                aggregates=aggregates,
                contributions=contributions,
                response_model=response_model,
                kind_filters=read_kind_filters(kind_filter_values).kinds,
                role=role,
            )
        )

    return dashboard_router


@router.get(
    "/temperature-trends",
    response_model=ApiResponse[MonitoringTemperatureTrendsResponse],
    dependencies=[min_role(Role.VIEWER)],
)
async def get_temperature_trends(
    hours: int = Query(default=24, ge=1, le=168, alias="_hours"),
    field_summary_window: Any = Depends(get_field_summary_window),
) -> ApiResponse[MonitoringTemperatureTrendsResponse]:
    """Get temperature trend data from field summary."""
    return envelope(
        get_temperature_trends_query(
            hours=hours,
            field_summary_window=field_summary_window,
        )
    )
