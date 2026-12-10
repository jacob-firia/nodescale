# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""CacheControlMiddleware must not pin the SPA shell.

``/assets/`` holds the hashed bundle *and* SPA routes (``/assets/devices/:id``).
The catch-all answers those routes with index.html marked ``no-store``; if the
middleware overwrites that with ``immutable``, a device page opened by deep link
is cached for a year and keeps loading one build's bundle across every deploy.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from src.api.middleware.request import CacheControlMiddleware

pytestmark = pytest.mark.unit

_IMMUTABLE = "public, max-age=31536000, immutable"
_NO_STORE = "no-cache, no-store, must-revalidate"


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.add_middleware(CacheControlMiddleware)

    @app.get("/assets/index-abc123.js")
    def bundle() -> Response:
        return Response("js", media_type="application/javascript")

    @app.get("/assets/devices/{device_id}/overview")
    def spa_route(device_id: str) -> Response:
        return Response("<html>", media_type="text/html", headers={"Cache-Control": _NO_STORE})

    @app.get("/login")
    def login() -> Response:
        return Response("<html>", media_type="text/html")

    return TestClient(app)


def test_hashed_asset_is_immutable(client: TestClient) -> None:
    assert client.get("/assets/index-abc123.js").headers["cache-control"] == _IMMUTABLE


def test_spa_route_under_assets_keeps_no_store(client: TestClient) -> None:
    resp = client.get("/assets/devices/node-00:00:5E:EF:10:00:00:0A/overview")
    assert resp.headers["cache-control"] == _NO_STORE


def test_path_outside_assets_is_untouched(client: TestClient) -> None:
    assert "cache-control" not in client.get("/login").headers
