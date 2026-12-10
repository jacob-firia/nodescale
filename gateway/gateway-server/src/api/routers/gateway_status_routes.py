# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Gateway status and settings read endpoints."""

import logging
from collections.abc import Sequence
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.api.authz import Role, min_role
from src.api.dependencies import (
    get_fget_payload_monitor,
    get_gateway_instance,
    get_gateway_service,
    get_node_registry,
    get_rcp_health_monitor,
)
from src.core.gateway.display_units import DisplayUnitSetting
from src.core.gateway.use_cases.queries.get_gateway_status import compute_gateway_status
from src.core.gateway.use_cases.services.gateway_service import GatewayConfig, GatewayConfigService
from src.core.gateway.use_cases.services.gateway_settings_service import (
    GatewaySettingsNotInitializedError,
    GatewaySettingsService,
)
from src.infrastructure.config import get_settings
from src.infrastructure.database import get_db
from src.infrastructure.errors import ApiError
from src.infrastructure.persistence.models.gateway_models import GatewaySettingsModel
from src.infrastructure.providers.gateway.hardware_id import get_gateway_serial
from src.infrastructure.response.envelope import ApiResponse, envelope

log = logging.getLogger(__name__)


def _get_merged_config(db: Session) -> GatewayConfig:
    """Get merged gateway configuration (DB settings + app defaults)."""
    settings_row = db.query(GatewaySettingsModel).first()
    assert settings_row is not None, "Settings should exist (ensured at startup)"

    settings = get_settings()
    defaults = GatewayConfigService.get_default_config(settings)
    return GatewayConfigService.merge_with_defaults(
        settings_row.gateway_lat,
        settings_row.gateway_lng,
        settings_row.gateway_timezone,
        settings_row.site_name,
        defaults,
    )


def build_gateway_status_router(response_model: type[Any]) -> APIRouter:
    """Build the product-composed ``GET /status`` route.

    The response model is the product's: the model a pack gives the
    ``gateway_status`` response-model slot, naming the status rows its packs
    add (``PackRegistration.status_rows``), or ``CoreGatewayStatus`` when no
    pack gives one.
    """
    status_router = APIRouter()

    @status_router.get("/status", response_model=ApiResponse[response_model], dependencies=[min_role(Role.VIEWER)])  # type: ignore[valid-type]
    async def get_status(
        gateway_instance: Any = Depends(get_gateway_instance),
        gateway_service: Any = Depends(get_gateway_service),
        db: Session = Depends(get_db),
        node_registry: Any = Depends(get_node_registry),
        rcp_health_monitor: Any = Depends(get_rcp_health_monitor),
        fget_payload_monitor: Any = Depends(get_fget_payload_monitor),
    ) -> ApiResponse[Any]:
        """Get comprehensive gateway status."""
        config = _get_merged_config(db)
        settings = get_settings()
        gateway_id = get_gateway_serial(dev_override=settings.DEV_GATEWAY_SITE_NAME or None)
        return envelope(
            compute_gateway_status(
                config=config,
                gateway_id=gateway_id,
                gateway_instance=gateway_instance,
                gateway_service=gateway_service,
                node_registry=node_registry,
                rcp_health_monitor=rcp_health_monitor,
                fget_payload_monitor=fget_payload_monitor,
                model=response_model,
            )
        )

    return status_router


def build_gateway_settings_router(
    response_model: type[Any], display_units: Sequence[DisplayUnitSetting] = ()
) -> APIRouter:
    """Build the product-composed ``GET /settings`` route.

    The response model is the product's: the model a pack gives the
    ``gateway_settings`` response-model slot, or ``CoreGatewaySettingsResponse``
    when no pack gives one. Like the device view-model union, the route is
    assembled at the composition root (``src.app.create_app``) from that model
    rather than mounted statically here. The service builds the core's
    settings; FastAPI validates them into the composed model, so a field a pack
    adds and the core does not fill takes the pack model's default. The display
    units the packs add (``PackRegistration.display_units``) are read beside
    the core's settings, each under its own field.
    """
    settings_router = APIRouter()

    @settings_router.get("/settings", response_model=ApiResponse[response_model], dependencies=[min_role(Role.VIEWER)])  # type: ignore[valid-type]
    async def get_gateway_settings(
        db: Session = Depends(get_db),
    ) -> ApiResponse[Any]:
        """Get gateway settings."""
        try:
            service = GatewaySettingsService(db)
            settings = service.get_full_settings()
            if not display_units:
                return envelope(settings)
            pack_units = service.get_pack_display_units(display_units)
            return envelope(response_model.model_validate({**settings.model_dump(by_alias=False), **pack_units}))
        except GatewaySettingsNotInitializedError as exc:
            raise ApiError(
                status=500, title="Internal Server Error", detail="Gateway settings not initialized"
            ) from exc

    return settings_router
