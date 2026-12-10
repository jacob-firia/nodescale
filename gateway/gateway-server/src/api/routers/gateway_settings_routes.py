# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Gateway settings update endpoints.

Every route here changes the gateway's own settings (settings, site name and
notes, location, timezone, display units, the view-model cache). The
operator role runs a site, so every route here needs operator.
"""

from collections.abc import Sequence
from typing import Any

from fastapi import APIRouter, Depends

from src.api.authz.require import min_role
from src.api.dependencies import get_gateway_settings_service
from src.core.auth.roles import Role
from src.core.gateway.display_units import CORE_DISPLAY_UNIT_FIELDS, DisplayUnitSetting
from src.core.gateway.use_cases.schemas.gateway_schemas import (
    GatewayLocationUpdateRequest,
    GatewayLocationUpdateResponse,
    GatewaySettingsUpdateRequest,
    GatewaySettingsUpdateResponse,
    GatewaySiteNameUpdateRequest,
    GatewaySiteNameUpdateResponse,
    GatewaySiteNotesUpdateRequest,
    GatewaySiteNotesUpdateResponse,
    GatewayTimezoneUpdateRequest,
    GatewayTimezoneUpdateResponse,
    ViewModelCacheUpdateRequest,
    ViewModelCacheUpdateResponse,
)
from src.core.gateway.use_cases.services.gateway_settings_service import (
    GatewaySettingsNotInitializedError,
    GatewaySettingsService,
    GatewaySettingsValidationError,
)
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope

# Roles are declared per route; every one is operator (site care, not the
# gateway's container management, which is owner-only).
router = APIRouter()


def _not_initialized(err: GatewaySettingsNotInitializedError) -> ApiError:
    return ApiError(status=500, title="Internal Server Error", detail=str(err))


def _validation_error(err: GatewaySettingsValidationError) -> ApiError:
    return ApiError(
        status=400,
        title="Bad Request",
        detail=err.detail,
        type_uri="urn:problem-type:validation-error",
    )


@router.put(
    "/settings", dependencies=[min_role(Role.OPERATOR)], response_model=ApiResponse[GatewaySettingsUpdateResponse]
)
async def update_settings(
    body: GatewaySettingsUpdateRequest,
    svc: GatewaySettingsService = Depends(get_gateway_settings_service),
) -> ApiResponse[GatewaySettingsUpdateResponse]:
    """Update gateway settings."""
    try:
        svc.update_full(body)
    except GatewaySettingsValidationError as err:
        raise _validation_error(err) from err
    except GatewaySettingsNotInitializedError as err:
        raise _not_initialized(err) from err
    return envelope(GatewaySettingsUpdateResponse(status="updated"))


@router.put(
    "/site-name", dependencies=[min_role(Role.OPERATOR)], response_model=ApiResponse[GatewaySiteNameUpdateResponse]
)
async def update_site_name(
    body: GatewaySiteNameUpdateRequest,
    svc: GatewaySettingsService = Depends(get_gateway_settings_service),
) -> ApiResponse[GatewaySiteNameUpdateResponse]:
    """Update gateway site name."""
    try:
        old_site_name, new_site_name = svc.update_site_name(body.site_name)
    except GatewaySettingsNotInitializedError as err:
        raise _not_initialized(err) from err
    return envelope(
        GatewaySiteNameUpdateResponse(
            status="success",
            old_site_name=old_site_name,
            new_site_name=new_site_name,
            message=f"Site name updated to '{new_site_name}'",
        )
    )


@router.put(
    "/site-notes", dependencies=[min_role(Role.OPERATOR)], response_model=ApiResponse[GatewaySiteNotesUpdateResponse]
)
async def update_site_notes(
    body: GatewaySiteNotesUpdateRequest,
    svc: GatewaySettingsService = Depends(get_gateway_settings_service),
) -> ApiResponse[GatewaySiteNotesUpdateResponse]:
    """Replace the site-wide note.

    Last write wins. This is one shared paragraph, not a log — contacts, gate
    codes, "the north access road floods" — so there is nothing to merge, and
    the per-device note log is where anything worth attributing belongs.
    """
    try:
        svc.update_site_notes(body.site_notes)
    except GatewaySettingsNotInitializedError as err:
        raise _not_initialized(err) from err
    return envelope(GatewaySiteNotesUpdateResponse(status="updated", site_notes=svc.get_full_settings().site_notes))


@router.put(
    "/location", dependencies=[min_role(Role.OPERATOR)], response_model=ApiResponse[GatewayLocationUpdateResponse]
)
async def update_location(
    body: GatewayLocationUpdateRequest,
    svc: GatewaySettingsService = Depends(get_gateway_settings_service),
) -> ApiResponse[GatewayLocationUpdateResponse]:
    """Update gateway location coordinates."""
    try:
        old_lat, old_lng = svc.update_location(body.gateway_lat, body.gateway_lng)
    except GatewaySettingsValidationError as err:
        raise _validation_error(err) from err
    except GatewaySettingsNotInitializedError as err:
        raise _not_initialized(err) from err
    return envelope(
        GatewayLocationUpdateResponse(
            status="success",
            old_lat=old_lat,
            old_lng=old_lng,
            new_lat=body.gateway_lat,
            new_lng=body.gateway_lng,
            message=f"Location updated to ({body.gateway_lat}, {body.gateway_lng})",
        )
    )


@router.put(
    "/timezone", dependencies=[min_role(Role.OPERATOR)], response_model=ApiResponse[GatewayTimezoneUpdateResponse]
)
async def update_timezone(
    body: GatewayTimezoneUpdateRequest,
    svc: GatewaySettingsService = Depends(get_gateway_settings_service),
) -> ApiResponse[GatewayTimezoneUpdateResponse]:
    """Update gateway timezone."""
    try:
        old_timezone = svc.update_timezone(body.gateway_timezone)
    except GatewaySettingsValidationError as err:
        raise _validation_error(err) from err
    except GatewaySettingsNotInitializedError as err:
        raise _not_initialized(err) from err
    return envelope(
        GatewayTimezoneUpdateResponse(
            status="success",
            old_timezone=old_timezone,
            new_timezone=body.gateway_timezone,
            message=f"Timezone updated to '{body.gateway_timezone}'",
        )
    )


# --- View-model cache toggle ---


@router.patch(
    "/settings/cache", dependencies=[min_role(Role.OPERATOR)], response_model=ApiResponse[ViewModelCacheUpdateResponse]
)
async def update_view_model_cache(
    body: ViewModelCacheUpdateRequest,
    svc: GatewaySettingsService = Depends(get_gateway_settings_service),
) -> ApiResponse[ViewModelCacheUpdateResponse]:
    """Enable or disable the server-side view-model cache at runtime.

    When disabled the gateway rebuilds view models on every poll request
    instead of serving from the in-memory cache.  Intended for diagnostic use.
    """
    try:
        svc.set_view_model_cache_enabled(enabled=body.view_model_cache_enabled)
    except GatewaySettingsNotInitializedError as err:
        raise _not_initialized(err) from err
    return envelope(
        ViewModelCacheUpdateResponse(
            status="updated",
            view_model_cache_enabled=body.view_model_cache_enabled,
        )
    )


def build_display_units_router(
    request_model: type[Any],
    response_model: type[Any],
    units: Sequence[DisplayUnitSetting] = (),
) -> APIRouter:
    """Build the product-composed ``PUT /display-units`` route.

    The models are the product's: those a pack gives the
    ``display_units_request`` and ``display_units_response`` response-model
    slots, or the core's. ``units`` are the display units the packs add
    (``PackRegistration.display_units``); each field of the request beyond the
    core's two names one of them, and is saved with the core's units in one
    transaction.
    """
    units_router = APIRouter()

    @units_router.put(
        "/display-units",
        dependencies=[min_role(Role.OPERATOR)],
        response_model=ApiResponse[response_model],  # type: ignore[valid-type]
    )
    async def update_display_units(
        body: request_model,  # type: ignore[valid-type]
        svc: GatewaySettingsService = Depends(get_gateway_settings_service),
    ) -> ApiResponse[Any]:
        """Update the site-wide display units."""
        values = body.model_dump(by_alias=False)  # type: ignore[attr-defined]
        pack_values = {name: value for name, value in values.items() if name not in CORE_DISPLAY_UNIT_FIELDS}
        try:
            svc.update_display_units(
                values["temperature_unit"],
                values["length_unit"],
                pack_units=units,
                pack_values=pack_values,
            )
        except GatewaySettingsValidationError as err:
            raise _validation_error(err) from err
        except GatewaySettingsNotInitializedError as err:
            raise _not_initialized(err) from err
        return envelope(
            response_model.model_validate(
                {**values, "status": "success", "message": "Display units updated"},
            )
        )

    return units_router
