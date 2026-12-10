# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Router for the operator home page SiteViewModel.

``/api/v1/site`` is a static *core* route serving a *shared* schema whose response
model is composed per product (mirroring the device view-model union and the
gateway-settings response composition). ``build_site_router`` is
the composition-time factory: ``src.app.create_app`` calls it with the
pack-composed response model (a pack's ``SiteViewModel`` subclass or the generic
``CoreSiteViewModel``), and the actual builder is resolved per request from
``app.state.get_site_view_model`` (the composed HTTP builder). The service always
builds the composed VM object; a product whose packs add no rollup sections neither
serves nor advertises them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends, Request

from src.api.authz.require import min_role
from src.api.dependencies import (
    get_alarm_registry,
    get_gateway_instance,
    get_gateway_service,
    get_gateway_settings_service,
    get_node_registry,
    get_view_model_cache,
)
from src.api.dependencies.site_deps import get_site_view_model_use_case
from src.core.auth.roles import Role
from src.core.gateway.use_cases.queries.get_gateway_status import compute_gateway_status
from src.core.gateway.use_cases.schemas.gateway_schemas import CoreGatewayStatus
from src.core.gateway.use_cases.services.gateway_service import GatewayConfigService
from src.core.site.schemas.site_view_model import CoreSiteViewModel
from src.infrastructure.config import get_settings
from src.infrastructure.database import get_db
from src.infrastructure.persistence.models.gateway_models import GatewaySettingsModel
from src.infrastructure.providers.gateway.hardware_id import get_gateway_serial
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.core.devices.node_domain import NodeRegistry


def _get_merged_config(db: Session) -> Any:
    settings_row = db.query(GatewaySettingsModel).first()
    assert settings_row is not None, "Gateway settings not initialized"
    settings = get_settings()
    defaults = GatewayConfigService.get_default_config(settings)
    return GatewayConfigService.merge_with_defaults(
        settings_row.gateway_lat,
        settings_row.gateway_lng,
        settings_row.gateway_timezone,
        settings_row.site_name,
        defaults,
    )


def build_site_router(response_model: type[Any], status_model: type[Any] = CoreGatewayStatus) -> APIRouter:
    """Build the product-composed ``GET /api/v1/site`` route.

    The response model differs by product: a product whose packs add rollup
    sections composes their ``SiteViewModel`` subclass, while one whose packs add
    none composes ``CoreSiteViewModel`` (a generic asset rollup). Like the device view-model union and gateway-settings
    router, the route is assembled at the composition root
    (``src.app.create_app``) from the pack-contributed model. The per-request
    builder (``app.state.get_site_view_model``) is likewise product-composed, so a
    product whose packs add no sections both serves and advertises only the generic shape.
    ``status_model`` is the product's gateway status model, so the builder sees
    the status rows its packs add.
    """
    router = APIRouter(prefix="/api/v1", tags=["site"])

    @router.get(
        "/site",
        response_model=ApiResponse[response_model],  # type: ignore[valid-type]
        summary="Get the operator-facing SiteViewModel",
        dependencies=[min_role(Role.VIEWER)],
    )
    async def get_site(
        request: Request,
        cache: Any = Depends(get_view_model_cache),
        settings_service: Any = Depends(get_gateway_settings_service),
        gateway_instance: Any = Depends(get_gateway_instance),
        gateway_service: Any = Depends(get_gateway_service),
        db: Session = Depends(get_db),
        store: Any = Depends(get_store),
        alarm_registry: Any = Depends(get_alarm_registry),
        node_registry: NodeRegistry = Depends(get_node_registry),
        get_site_view_model: Any = Depends(get_site_view_model_use_case),
    ) -> ApiResponse[Any]:
        """Returns the SiteViewModel — fleet rollup, system health and each pack's sections."""
        config = _get_merged_config(db)
        settings = get_settings()
        gateway_id = get_gateway_serial(dev_override=settings.DEV_GATEWAY_SITE_NAME or None)
        gateway_status = compute_gateway_status(
            config=config,
            gateway_id=gateway_id,
            gateway_instance=gateway_instance,
            gateway_service=gateway_service,
            node_registry=node_registry,
            model=status_model,
        )

        # The services the packs handed over by name are on app.state; a pack's
        # builder reads its own through this, and the route names none of them.
        def service_of(name: str) -> Any:
            return getattr(request.app.state, name, None)

        if cache is not None and settings_service.get_view_model_cache_enabled():
            node_vms = cache.all_node_vms()
        else:
            # Cache-off fallback: the one context-rich construction path. Mirrors the
            # cache-on recompute (per-device context, cache-consistent ids).
            from src.core.devices.use_cases.queries.get_device_view_models import (
                get_device_view_models,
            )

            node_vms = get_device_view_models(
                node_registry=node_registry,
                store=store,
                gateway_context_service=getattr(request.app.state, "gateway_context_service", None),
            )

        # The product's builder takes what its own sections read from these: the
        # route gathers once, and a pack's builder derives its rows and its
        # alarm-driven summaries from the live state, the alarms and its own
        # services.
        site_vm = get_site_view_model(
            gateway_status=gateway_status,
            node_view_models=node_vms,
            service_of=service_of,
            store=store,
            alarm_registry=alarm_registry,
            node_registry=node_registry,
        )
        return envelope(site_vm)

    return router


# Module-level core router: kept so ``src.api.routers.__init__`` can still export
# ``site_router``. It serves the generic shape and is NOT mounted directly —
# ``src.app.create_app`` builds and mounts the product-composed router instead
# (mirroring the gateway-settings / device view-model composition).
router = build_site_router(CoreSiteViewModel)
