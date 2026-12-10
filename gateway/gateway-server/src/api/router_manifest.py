# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The core API router manifest.

The composition root's router wiring is the product seam: which HTTP surface a
product serves is decided by the packs it composes, not by a flat
``include_router`` block. ``core_api_routers()`` is the baseline every product
mounts. The alarm engine's routers are core, and packs contribute catalogs.

A pack contributes its own routers through ``PackRegistration.routers``. A
product that does not compose a pack serves none of its routes, so they answer
404.
``composed_api_routers(packs)`` is a product's whole HTTP surface, in mounting
order: the health checks, the baseline, the diagnostic lanes, the core route
groups whose shape the packs compose, then each pack's routers (the product's
OpenAPI snapshot is the wire record of that). ``src.app.create_app`` mounts it,
then the dev routers where the settings turn them on.

The router objects themselves live under ``src.api.routers``; this module owns
only the grouping.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, NamedTuple

from src.api.routers import (
    admin_router,
    agent_token_router,
    alarms_router,
    asset_tag_router,
    auth_router,
    bulk_commissioning_router,
    commands_router,
    connector_router,
    devices_router,
    facts_router,
    firmware_router,
    gateway_router,
    me_router,
    monitoring_router,
    nodes_router,
    observability_router,
    overlays_router,
    setup_router,
    system_router,
    users_router,
    welcome_router,
)
from src.api.routers.alarm_routes import build_alarm_list_router
from src.api.routers.asset_tag_routes import build_asset_tag_types_router
from src.api.routers.commissioning_routes import build_commissioning_router
from src.api.routers.device_view_model_routes import build_device_view_model_router, validate_view_model_variants
from src.api.routers.diag_routes import router as diag_router
from src.api.routers.gateway_settings_routes import build_display_units_router
from src.api.routers.gateway_status_routes import build_gateway_settings_router, build_gateway_status_router
from src.api.routers.health_routes import router as health_router
from src.api.routers.internal.diag import router as internal_diag_router
from src.api.routers.internal.resync import router as internal_resync_router
from src.api.routers.monitoring_routes import build_dashboard_router
from src.api.routers.node_routes_alarms import build_node_alarm_history_router
from src.api.routers.node_routes_bulk import build_node_bulk_router
from src.api.routers.node_routes_device import build_commission_router
from src.api.routers.node_routes_list import build_node_list_router
from src.api.routers.site_routes import build_site_router
from src.composition.response_models import composed_response_model
from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import AssetTagTypesResponse
from src.core.devices.schemas.bulk_job_schemas import BulkJobResponse
from src.core.devices.schemas.node import NodeDetail, NodeSummaryFlat
from src.core.gateway.use_cases.schemas.gateway_schemas import (
    CoreGatewayDisplayUnitsUpdateRequest,
    CoreGatewayDisplayUnitsUpdateResponse,
    CoreGatewaySettingsResponse,
    CoreGatewayStatus,
)
from src.core.site.schemas.site_view_model import CoreSiteViewModel

if TYPE_CHECKING:
    from collections.abc import Sequence

    from fastapi import APIRouter

    from src.composition.contract import PackRegistration


class Mount(NamedTuple):
    """One router as a product mounts it: under ``prefix``, with ``tags``."""

    router: APIRouter
    prefix: str = ""
    tags: tuple[str, ...] = ()

    def include_kwargs(self) -> dict[str, Any]:
        """The ``include_router`` keywords, only those it sets (so a router keeps its own tags otherwise)."""
        return {
            **({"prefix": self.prefix} if self.prefix else {}),
            **({"tags": list(self.tags)} if self.tags else {}),
        }


def core_api_routers() -> tuple[APIRouter, ...]:
    """The core baseline routers, mounted by every product.

    Includes the unified-commands observability surface (``devices_router`` /
    ``commands_router``).

    Nine core route groups are NOT listed here because their shape is composed per
    product (``composed_api_routers``): the device
    view-model union (``/api/v1/devices``), the gateway-settings response
    (``/api/v1/gateway/settings``), the operator ``SiteViewModel``
    (``/api/v1/site``, ``build_site_router``), the dashboard
    (``/api/v1/monitoring/dashboard``), the device list
    (``GET /api/v1/nodes``), the bulk property job
    (``POST /api/v1/nodes/bulk/properties``), the alarm list and its
    counts (``GET /api/v1/alarms`` and ``/counts``, whose device-kind filters
    are the product's kinds), and the commissioning reads
    (``/api/v1/commissioning``, ``build_commissioning_router``), and the asset
    tag types (``GET /api/v1/asset-tags/types``). All nine are
    core route groups every product mounts; only their response model or their
    filters differ between products.
    """
    return (
        auth_router,
        setup_router,
        welcome_router,
        users_router,
        me_router,
        nodes_router,
        alarms_router,
        overlays_router,
        observability_router,
        admin_router,
        gateway_router,
        monitoring_router,
        firmware_router,
        asset_tag_router,
        bulk_commissioning_router,
        system_router,
        devices_router,
        commands_router,
        connector_router,
        facts_router,
        agent_token_router,
    )


def _view_model_variants(packs: Sequence[PackRegistration]) -> list[type[Any]]:
    """The packs' view-model variants, deduped in registration order."""
    seen: set[type[Any]] = set()
    variants: list[type[Any]] = []
    for pack in packs:
        for variant in pack.view_model_variants:
            if variant not in seen:
                seen.add(variant)
                variants.append(variant)
    return variants


def composed_api_routers(packs: Sequence[PackRegistration]) -> tuple[Mount, ...]:
    """Every router a product composing ``packs`` mounts, in order; the dev routers aside.

    The health and readiness checks come first, then the baseline
    (``core_api_routers``), then the two diagnostic lanes: one body of
    read-only handlers on two differently-authenticated routes,
    ``/api/v1/diag`` for remote callers and ``/api/internal/diag`` for
    on-box sidecars, which hold no credential. They are a matched pair,
    since mounting one lane without the other removes a caller's only route
    in. The loopback route the management sidecar posts the cloud's resync request to
    follows, so the cloud relearns every active alarm. A pack's reads on the
    lanes (``PackRegistration.diag_routers``) are mounted only by a product
    that composed the pack: mounted everywhere, they would answer "not
    initialized" where the pack is absent, which reads as a broken feature
    rather than an absent one.

    Then the core route groups whose response model or filters the packs
    compose (see ``core_api_routers``). The device view-model union's
    variants are the packs' ``view_model_variants``, deduped in
    registration order; ``build_device_view_model_router`` always appends
    the generic ("unknown") variant, so a product whose packs contribute
    none serves a generic-only surface. ``GET /api/v1/gateway/status``
    serves the first pack's ``gateway_status`` model, which names the status
    rows its packs add, else ``CoreGatewayStatus``. ``GET /api/v1/site`` serves the
    first pack's site rollup model, else the generic ``CoreSiteViewModel``.
    Each pack's own routers come last.
    """
    site_response_model: type[Any] = next(
        (p.site_rollup.response_model for p in packs if p.site_rollup is not None),
        CoreSiteViewModel,
    )
    display_units = tuple(unit for p in packs for unit in p.display_units)
    status_model = composed_response_model(packs, "gateway_status", CoreGatewayStatus)
    return (
        Mount(health_router),
        *(Mount(router) for router in core_api_routers()),
        Mount(diag_router),
        Mount(internal_diag_router),
        Mount(internal_resync_router),
        *(Mount(router) for pack in packs for router in pack.diag_routers),
        Mount(
            build_device_view_model_router(validate_view_model_variants(_view_model_variants(packs))),
            prefix="/api/v1/devices",
            tags=("Devices",),
        ),
        Mount(
            build_gateway_status_router(status_model),
            prefix="/api/v1/gateway",
            tags=("Gateway",),
        ),
        Mount(
            build_gateway_settings_router(
                composed_response_model(packs, "gateway_settings", CoreGatewaySettingsResponse),
                display_units,
            ),
            prefix="/api/v1/gateway",
            tags=("Gateway",),
        ),
        Mount(
            build_display_units_router(
                composed_response_model(packs, "display_units_request", CoreGatewayDisplayUnitsUpdateRequest),
                composed_response_model(packs, "display_units_response", CoreGatewayDisplayUnitsUpdateResponse),
                display_units,
            ),
            prefix="/api/v1/gateway",
            tags=("Gateway",),
        ),
        Mount(build_site_router(site_response_model, status_model)),
        Mount(build_dashboard_router(packs)),
        Mount(build_alarm_list_router()),
        Mount(build_node_alarm_history_router(), prefix="/api/v1/nodes", tags=("Nodes",)),
        Mount(build_commissioning_router(packs)),
        Mount(build_asset_tag_types_router(composed_response_model(packs, "asset_tag_types", AssetTagTypesResponse))),
        Mount(
            build_node_bulk_router(composed_response_model(packs, "bulk_job", BulkJobResponse)),
            prefix="/api/v1/nodes",
            tags=("Nodes",),
        ),
        Mount(build_commission_router(packs), prefix="/api/v1/nodes", tags=("Nodes",)),
        Mount(
            build_node_list_router(
                composed_response_model(packs, "node_summary", NodeSummaryFlat),
                composed_response_model(packs, "node_detail", NodeDetail),
            ),
            prefix="/api/v1/nodes",
            tags=("Nodes",),
        ),
        *(Mount(router) for pack in packs for router in pack.routers),
    )
