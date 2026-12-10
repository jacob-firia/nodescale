# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the product-composed gateway-settings router factory.

`build_gateway_settings_router` assembles the `GET /api/v1/gateway/settings`
route over a product-supplied response model, so a product whose packs add
no settings serves the core's model, and a pack's wider model adds its
members. These tests prove both shapes without booting the whole app or
touching the committed OpenAPI snapshots.
"""

from __future__ import annotations

from typing import Optional

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routers.gateway_status_routes import build_gateway_settings_router
from src.core.gateway.use_cases.schemas.gateway_schemas import CoreGatewaySettingsResponse
from src.infrastructure.database import get_db
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit


class WidgetSettingsResponse(CoreGatewaySettingsResponse):
    """A pack's wider settings model: the core's plus one member the core never fills."""

    widget_defaults: Optional[dict[str, int]] = None


def _settings_app(response_model: type) -> FastAPI:
    """Mount the composed settings router on a bare app under the gateway prefix."""
    app = FastAPI()
    app.include_router(
        build_gateway_settings_router(response_model),
        prefix="/api/v1/gateway",
        tags=["Gateway"],
    )
    return app


def test_core_shape_openapi_has_only_the_core_members() -> None:
    """A product whose packs add no settings advertises the core's model alone."""
    schemas = _settings_app(CoreGatewaySettingsResponse).openapi()["components"]["schemas"]

    assert "CoreGatewaySettingsResponse" in schemas
    assert "widgetDefaults" not in schemas["CoreGatewaySettingsResponse"]["properties"]


def test_a_pack_model_adds_its_members() -> None:
    schemas = _settings_app(WidgetSettingsResponse).openapi()["components"]["schemas"]

    assert "widgetDefaults" in schemas["WidgetSettingsResponse"]["properties"]


def test_the_core_settings_validate_into_the_pack_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """The service builds the core's settings; a member the core does not fill takes the pack's default."""
    from src.api.routers import gateway_status_routes

    core = CoreGatewaySettingsResponse(site_name="Site")

    class _Service:
        def __init__(self, _db: object) -> None:
            pass

        def get_full_settings(self) -> CoreGatewaySettingsResponse:
            return core

    monkeypatch.setattr(gateway_status_routes, "GatewaySettingsService", _Service)
    app = sign_in(_settings_app(WidgetSettingsResponse))
    app.dependency_overrides[get_db] = lambda: None
    data = TestClient(app).get("/api/v1/gateway/settings").json()["data"]

    assert data["siteName"] == "Site"
    assert data["widgetDefaults"] is None


def test_settings_route_path_and_operation_id_stable() -> None:
    """Both shapes serve GET /api/v1/gateway/settings with the historical operationId + tag."""
    for model in (CoreGatewaySettingsResponse, WidgetSettingsResponse):
        op = _settings_app(model).openapi()["paths"]["/api/v1/gateway/settings"]["get"]
        assert op["operationId"] == "get_gateway_settings_api_v1_gateway_settings_get"
        assert op["tags"] == ["Gateway"]
