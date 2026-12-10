# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""PUT /api/v1/gateway/meshes/{radio}: a Wi-SUN name outside the node's rule is refused with 422.

The request never reaches the radio files: the body is refused before the
route runs, with the same rule the rename routes and the nodes hold.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi import APIRouter, FastAPI, Request
from fastapi.testclient import TestClient

from src.api.dependencies import (
    get_mesh_tuning_store,
    get_radio_files,
    get_radio_firmware,
    get_radio_protocols,
    get_radio_services,
    get_wsbrd_gate,
)

pytestmark = pytest.mark.unit


def _client(files: MagicMock) -> TestClient:
    from src.api.routers.gateway_mesh_routes import router as gateway_mesh_router

    app = FastAPI()
    gateway = APIRouter(prefix="/api/v1/gateway")
    gateway.include_router(gateway_mesh_router)
    app.include_router(gateway)
    app.dependency_overrides[get_radio_files] = lambda: files
    for dependency in (
        get_radio_services,
        get_mesh_tuning_store,
        get_radio_protocols,
        get_wsbrd_gate,
        get_radio_firmware,
    ):
        app.dependency_overrides[dependency] = lambda: MagicMock()

    @app.middleware("http")
    async def _as_owner(request: Request, call_next: Any) -> Any:
        request.state.user = {"username": "owner", "role": "owner"}
        return await call_next(request)

    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("name", ["my site", "UNCONFIGURED", "back\\slash"])
def test_a_wisun_name_with_a_space_or_outside_the_rule_is_refused(name: str) -> None:
    files = MagicMock()
    response = _client(files).put(
        "/api/v1/gateway/meshes/subghz",
        json={"protocol": "wisun", "wisun": {"networkName": name}, "confirmNewNetwork": True},
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "wisun", "networkName"]
    files.write.assert_not_called()
