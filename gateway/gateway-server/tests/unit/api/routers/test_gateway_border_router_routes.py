# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the wsbrd border-router network-refresh endpoints.

Covers POST /api/v1/gateway/pan-version/increment and
POST /api/v1/gateway/rpl-dodag-version/increment.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_border_router_control
from src.infrastructure.errors import ApiError, api_error_handler
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit


def _make_app(br_control: object) -> FastAPI:
    from src.api.routers.gateway_mesh_routes import router as gateway_mesh_router

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    gateway = APIRouter(prefix="/api/v1/gateway")
    gateway.include_router(gateway_mesh_router)
    app.include_router(gateway)
    app.dependency_overrides[get_border_router_control] = lambda: br_control
    return app


def test_increment_pan_version_delegates_and_returns_envelope() -> None:
    br_control = AsyncMock()
    br_control.increment_pan_version.return_value = {"status": "success", "message": "ok"}
    client = TestClient(_make_app(br_control))

    response = client.post("/api/v1/gateway/pan-version/increment")

    assert response.status_code == 200
    assert response.json()["data"] == {"status": "success", "message": "ok"}
    br_control.increment_pan_version.assert_awaited_once_with()


def test_increment_rpl_dodag_version_delegates_and_returns_envelope() -> None:
    br_control = AsyncMock()
    br_control.increment_rpl_dodag_version.return_value = {"status": "success", "message": "ok"}
    client = TestClient(_make_app(br_control))

    response = client.post("/api/v1/gateway/rpl-dodag-version/increment")

    assert response.status_code == 200
    assert response.json()["data"] == {"status": "success", "message": "ok"}
    br_control.increment_rpl_dodag_version.assert_awaited_once_with()
