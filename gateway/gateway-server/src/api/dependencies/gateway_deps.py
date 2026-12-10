# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Gateway feature FastAPI dependencies."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Depends, Request

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

from src.api.dependencies._resolver import _resolve_from_state
from src.api.dependencies.mesh_deps import (
    get_meshes,  # noqa: F401 -- re-exported: the routes and tests import it from here
)
from src.core.gateway.use_cases.services.gateway_settings_service import GatewaySettingsService
from src.infrastructure.database import get_db
from src.infrastructure.persistence.repositories.mesh_tuning_repository import MeshTuningRepository


async def get_gateway_instance(request: Request) -> Any:
    """Get gateway instance from app.state.

    Raises:
        ApiError: If gateway instance not initialized.
    """
    return _resolve_from_state(request, "gateway_instance", object)


async def get_gateway_service(request: Request) -> Any:
    """Get gateway service (mesh service) from app.state.

    Raises:
        ApiError: If gateway service not initialized.
    """
    return _resolve_from_state(request, "gateway_service", object)


async def get_rcp_health_monitor(request: Request) -> Any:
    """The RCP health monitor from app.state, or None on a gateway that runs none."""
    return getattr(request.app.state, "rcp_health_monitor", None)


async def get_fget_payload_monitor(request: Request) -> Any:
    """The fget payload monitor from app.state, or None if it failed to start."""
    return getattr(request.app.state, "fget_payload_monitor", None)


def get_gateway_settings_service(request: Request, db: Session = Depends(get_db)) -> GatewaySettingsService:
    """Build GatewaySettingsService from the current DB session.

    Hands it the app's site-location listeners, so a location saved through
    any route reaches everything that follows the site (a pack's fetches). Absent
    before startup wires them, in which case a save notifies no one.
    """
    return GatewaySettingsService(db, location_listeners=getattr(request.app.state, "site_location_listeners", None))


async def get_radio_files(request: Request) -> Any:
    """The gateway's radios and their files (``RadioFilesPort``) from app.state.

    Raises:
        ApiError: If the mesh service is not initialized.
    """
    return _resolve_from_state(request, "radio_files", object)


async def get_radio_firmware(request: Request) -> Any:
    """What the host flashed each radio with (``RadioFirmwarePort``) from app.state.

    Raises:
        ApiError: If the app was built without it.
    """
    return _resolve_from_state(request, "radio_firmware", object)


async def get_radio_protocols(request: Request) -> Any:
    """What each radio can run (``border_router.radios.RadioProtocols``) from app.state.

    Raises:
        ApiError: If the app was built without it.
    """
    return _resolve_from_state(request, "radio_protocols", object)


async def get_radio_services(request: Request) -> Any:
    """The radio services and gateway-server's own restart (``RadioServicesPort``) from app.state.

    Raises:
        ApiError: If the mesh service is not initialized.
    """
    return _resolve_from_state(request, "radio_services", object)


def get_mesh_tuning_store(db: Session = Depends(get_db)) -> MeshTuningRepository:
    """Each radio's tuning, over the current DB session (``MeshTuningStorePort``)."""
    return MeshTuningRepository(db)


async def get_border_router_control(request: Request) -> Any:
    """Get the Wi-SUN mesh's border-router control client (wsbrd's) from app.state.

    Raises:
        ApiError: If the client is not initialized.
    """
    return _resolve_from_state(request, "border_router_control", object)
