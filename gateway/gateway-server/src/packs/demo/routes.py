# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The environmental sensor's own read endpoints.

Contributed by the demo pack (``src.packs.demo.registration``), not mounted
by the core baseline: only a product that composes the environmental sensor as a
device kind serves them. The ``device_id`` path parameter is the node id, as
on the per-device view-model route.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field

from src.api.authz.require import min_role
from src.api.dependencies._resolver import _resolve_from_state
from src.core.auth.roles import Role
from src.core.devices.node_queries import get_config
from src.core.shared.schemas.camel_model import CamelModel
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.store import get_store
from src.packs.demo.env_trends_registry import EnvTrendsRegistry
from src.packs.demo.services import ENV_TRENDS_REGISTRY

# Every route here only reads, so the viewer role is declared once on the router.
router = APIRouter(dependencies=[min_role(Role.VIEWER)])


class EnvironmentSample(CamelModel):
    """One environmental-sensor reading."""

    at: datetime = Field(description="When the gateway recorded it")
    air_temp: float | None = Field(description="Air temperature (°C), when the sensor had one")
    humidity: float | None = Field(description="Relative humidity (%), when the sensor had one")


class EnvironmentTrendsResponse(CamelModel):
    """Response for GET /api/v1/devices/{id}/environment-trends.

    The environmental sensor's recent samples (oldest first, bounded) and its
    hourly averages over the requested period.
    """

    period_hours: int = Field(description="Time period in hours for the hourly averages")
    temperature: list[float] = Field(description="Hourly average air temperature (°C), oldest first")
    humidity: list[float] = Field(description="Hourly average relative humidity (%), oldest first")
    samples: list[EnvironmentSample] = Field(description="Recent samples, oldest first")


def get_env_trends_registry(request: Request) -> EnvTrendsRegistry:
    """The sensor's trend series, which the pack's lifespan services publish on ``app.state``."""
    return _resolve_from_state(request, ENV_TRENDS_REGISTRY, EnvTrendsRegistry)


@router.get(
    "/{device_id}/environment-trends",
    response_model=ApiResponse[EnvironmentTrendsResponse],
    summary="Temperature and humidity trends of an environmental sensor",
)
async def get_environment_trends(
    device_id: str,
    hours: int = Query(default=12, ge=1, le=24, description="Hours of hourly averages"),
    store: Any = Depends(get_store),
    env_trends_registry: EnvTrendsRegistry = Depends(get_env_trends_registry),
) -> ApiResponse[EnvironmentTrendsResponse]:
    """The sensor's recent samples and hourly averages; empty series for a device with no readings."""
    config = get_config(store, device_id)
    if not config:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Device '{device_id}' not found",
            type_uri="urn:problem-type:node-not-found",
        )
    temperature, humidity = env_trends_registry.hourly(config.device_id, hours)
    samples = [
        EnvironmentSample(at=at, air_temp=air_temp, humidity=hum)
        for at, air_temp, hum in env_trends_registry.samples(config.device_id)
    ]
    return envelope(
        EnvironmentTrendsResponse(period_hours=hours, temperature=temperature, humidity=humidity, samples=samples)
    )
