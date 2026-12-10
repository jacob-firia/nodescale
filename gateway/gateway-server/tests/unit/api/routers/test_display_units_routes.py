# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The site's display units: the core's two, and one a pack adds.

``GET /api/v1/gateway/settings`` and ``PUT /api/v1/gateway/display-units`` are
built from the product's models. A probe pack stands in for one that adds a
pressure unit (``PackRegistration.display_units``), with its models in the
``gateway_settings``, ``display_units_request`` and ``display_units_response``
slots, over an in-memory settings row.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import Field
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from src.api.dependencies import get_gateway_settings_service
from src.api.routers.gateway_settings_routes import build_display_units_router
from src.api.routers.gateway_status_routes import build_gateway_settings_router
from src.core.gateway.display_units import DisplayUnitSetting
from src.core.gateway.use_cases.schemas.gateway_schemas import (
    CoreGatewayDisplayUnitsUpdateRequest,
    CoreGatewayDisplayUnitsUpdateResponse,
    CoreGatewaySettingsResponse,
)
from src.core.gateway.use_cases.services.gateway_settings_service import GatewaySettingsService
from src.infrastructure.database import get_db
from src.infrastructure.persistence.models.gateway_models import GatewaySettingsModel
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit

_UNITS = "/api/v1/gateway/display-units"
_SETTINGS = "/api/v1/gateway/settings"


class _Settings(CoreGatewaySettingsResponse):
    pressure_unit: str = "kpa"


class _Request(CoreGatewayDisplayUnitsUpdateRequest):
    pressure_unit: str = Field(..., pattern="^(kpa|psi)$")


class _Response(CoreGatewayDisplayUnitsUpdateResponse):
    pressure_unit: str


def _client(*, with_pack: bool) -> tuple[TestClient, dict[str, str | None]]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    GatewaySettingsModel.metadata.create_all(engine)  # test-local schema; Alembic owns the real one
    db = Session(engine)
    db.add(GatewaySettingsModel(id=1))
    db.commit()
    stored: dict[str, str | None] = {"pressure_unit": None}
    units: tuple[DisplayUnitSetting, ...] = ()
    if with_pack:
        units = (
            DisplayUnitSetting(
                field="pressure_unit",
                choices=("kpa", "psi"),
                default="kpa",
                load=lambda _db: stored["pressure_unit"],
                save=lambda _db, value: stored.__setitem__("pressure_unit", value),
            ),
        )
    models: tuple[Any, Any, Any] = (
        (_Settings, _Request, _Response)
        if with_pack
        else (CoreGatewaySettingsResponse, CoreGatewayDisplayUnitsUpdateRequest, CoreGatewayDisplayUnitsUpdateResponse)
    )
    app = sign_in(FastAPI())
    app.include_router(build_gateway_settings_router(models[0], units), prefix="/api/v1/gateway")
    app.include_router(build_display_units_router(models[1], models[2], units), prefix="/api/v1/gateway")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_gateway_settings_service] = lambda: GatewaySettingsService(db)
    return TestClient(app), stored


def test_the_core_writes_and_answers_its_two_units() -> None:
    client, _ = _client(with_pack=False)

    written = client.put(_UNITS, json={"temperatureUnit": "F", "lengthUnit": "ft"})

    assert written.status_code == 200, written.text
    assert written.json()["data"] == {
        "status": "success",
        "temperatureUnit": "F",
        "lengthUnit": "ft",
        "message": "Display units updated",
    }
    settings = client.get(_SETTINGS).json()["data"]
    assert (settings["temperatureUnit"], settings["lengthUnit"]) == ("F", "ft")
    # The core keeps its two units and no pack's.
    assert {key for key in settings if key.endswith("Unit")} == {"temperatureUnit", "lengthUnit"}


def test_a_pack_unit_is_served_written_and_answered() -> None:
    client, stored = _client(with_pack=True)
    assert client.get(_SETTINGS).json()["data"]["pressureUnit"] == "kpa"

    written = client.put(_UNITS, json={"temperatureUnit": "C", "lengthUnit": "m", "pressureUnit": "psi"})

    assert written.status_code == 200, written.text
    assert written.json()["data"]["pressureUnit"] == "psi"
    assert stored["pressure_unit"] == "psi"
    assert client.get(_SETTINGS).json()["data"]["pressureUnit"] == "psi"


def test_a_pack_unit_the_model_refuses_writes_nothing() -> None:
    client, stored = _client(with_pack=True)

    refused = client.put(_UNITS, json={"temperatureUnit": "F", "lengthUnit": "m", "pressureUnit": "bar"})

    assert refused.status_code == 422
    assert stored["pressure_unit"] is None
    assert client.get(_SETTINGS).json()["data"]["temperatureUnit"] == "C"
