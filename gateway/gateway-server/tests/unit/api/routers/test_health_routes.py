# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``GET /api/health``: starting, ok, or degraded with the services that failed."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routers.health_routes import router

pytestmark = pytest.mark.unit


def _client(registry: object | None) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    if registry is not None:
        app.state.service_registry = registry
    return TestClient(app)


def test_before_the_lifespan_publishes_its_services_the_gateway_is_starting() -> None:
    assert _client(None).get("/api/health").json() == {"status": "starting"}


def test_with_every_service_started_the_gateway_is_ok() -> None:
    assert _client(SimpleNamespace(failed=[])).get("/api/health").json() == {"status": "ok"}


def test_a_failed_service_makes_the_gateway_degraded_and_is_named() -> None:
    body = _client(SimpleNamespace(failed=["mqtt"])).get("/api/health").json()

    assert body == {"status": "degraded", "degraded": ["mqtt"]}
