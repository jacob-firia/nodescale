# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Monitoring feature FastAPI dependencies."""

from typing import Any

from fastapi import Depends, Request

from src.api.dependencies._resolver import _resolve_from_state
from src.core.devices.use_cases.monitoring_service import MonitoringService
from src.infrastructure.store.dependencies import get_store

from .alarm_registry_deps import get_alarm_registry
from .device_registry_deps import get_node_registry
from .gateway_deps import get_gateway_settings_service
from .view_model_cache_deps import get_view_model_cache


async def get_field_summary_window(request: Request) -> Any:
    """Get field summary TimeSeriesWindow from app.state."""
    return _resolve_from_state(request, "field_summary_window", object)


async def _get_mesh_service_optional(request: Request) -> Any:
    """Get mesh service from app.state, or None if not available."""
    try:
        return request.app.state.mesh_service
    except AttributeError:
        return None


async def _get_gateway_context_service_optional(request: Request) -> Any:
    """Get the composed gateway context service from app.state, or None if not available."""
    try:
        return request.app.state.gateway_context_service
    except AttributeError:
        return None


async def get_monitoring_service(
    store: Any = Depends(get_store),
    alarm_registry: Any = Depends(get_alarm_registry),
    mesh_service: Any = Depends(_get_mesh_service_optional),
    gateway_context_service: Any = Depends(_get_gateway_context_service_optional),
    node_registry: Any = Depends(get_node_registry),
    view_model_cache: Any = Depends(get_view_model_cache),
    settings_service: Any = Depends(get_gateway_settings_service),
) -> MonitoringService:
    """Get monitoring service instance.

    Args:
        store: Store for accessing node configs and node data
        alarm_registry: AlarmRegistry for active alarm counts
        mesh_service: Optional MeshService for mesh node access
        gateway_context_service: Optional gateway context service for the
            inline view-model build
        node_registry: NodeRegistry for live feature-set detection

    Returns:
        MonitoringService instance
    """
    return MonitoringService(
        store,
        alarm_registry,
        mesh_service,
        gateway_context_service,
        node_registry=node_registry,
        view_model_cache=view_model_cache,
        settings_service=settings_service,
    )


async def get_dashboard_contributions(request: Request) -> tuple[Any, ...]:
    """The packs' additions to the dashboard (``PackServices.dashboard_contributions``).

    Empty before the lifespan has run them, and for a product whose packs add
    none: the dashboard is then the core's alone.
    """
    return getattr(request.app.state, "dashboard_contributions", ())


async def get_temp_trends_registry(request: Request) -> Any:
    """Get per-device temperature trends registry from app.state."""
    return _resolve_from_state(request, "temp_trends_registry", object)
