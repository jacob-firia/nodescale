# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the link-quality verbs on the dev MockNet routes.

Mounts the mocknet router under ``/api/v1/dev`` with a stub manager, so the
request schemas and the response envelope are exercised without a lifespan.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_asset_tag_registry, get_mesh_service, get_mocknet_manager
from src.api.dependencies.auth_deps import get_current_user
from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry
from src.infrastructure.store.dependencies import get_store

pytestmark = pytest.mark.unit


def _make_app(manager: object) -> FastAPI:
    from src.api.routers.dev_mocknet_routes import router as mocknet_router

    app = FastAPI()
    # The routes are owner-only (viewer-roles); sign an owner in.
    app.dependency_overrides[get_current_user] = lambda: {"username": "dev", "role": "owner"}
    app.include_router(mocknet_router, prefix="/api/v1/dev")
    app.dependency_overrides[get_asset_tag_registry] = lambda: AssetTagRegistry()
    app.dependency_overrides[get_mocknet_manager] = lambda: manager
    app.dependency_overrides[get_mesh_service] = lambda: MagicMock()
    app.dependency_overrides[get_store] = lambda: MagicMock()
    return app


def test_fleet_link_quality_echoes_the_applied_link() -> None:
    manager = MagicMock()
    manager.send_fleet_command = AsyncMock(
        return_value={
            "success": True,
            "command": "fleet_link_quality",
            "affected": 196,
            "delay_ms": [300.0, 900.0],
            "loss_rate": 0.02,
        }
    )
    client = TestClient(_make_app(manager))

    resp = client.post(
        "/api/v1/dev/mocknet/fleet/command",
        json={"command": "fleet_link_quality", "args": {"delay_ms": [300, 900], "loss_rate": 0.02}},
    )

    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["affected"] == 196
    assert data["delayMs"] == [300.0, 900.0]
    assert data["lossRate"] == 0.02
    manager.send_fleet_command.assert_awaited_once_with(
        "fleet_link_quality", {"delay_ms": [300, 900], "loss_rate": 0.02}
    )


def test_node_set_link_quality_is_accepted() -> None:
    manager = MagicMock()
    manager.send_command = AsyncMock(return_value={"success": True, "delay_ms": [300.0, 300.0], "loss_rate": 0.0})
    client = TestClient(_make_app(manager))

    resp = client.post(
        "/api/v1/dev/mocknet/nodes/tst_node-1/command",
        json={"command": "set_link_quality", "args": {"delay_ms": 300}},
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["result"]["delay_ms"] == [300.0, 300.0]
