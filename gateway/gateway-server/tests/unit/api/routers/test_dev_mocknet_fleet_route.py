# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the dev MockNet fleet-command route.

Mounts the mocknet router under ``/api/v1/dev`` (matching the real dev router)
and overrides the ``get_mocknet_manager`` dependency with an async stub so the
route is exercised without the full server lifespan.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_asset_tag_registry, get_mocknet_manager
from src.api.dependencies.auth_deps import get_current_user
from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry

pytestmark = pytest.mark.unit


def _make_app(manager: object) -> FastAPI:
    from src.api.routers.dev_mocknet_routes import router as mocknet_router

    app = FastAPI()
    # The routes are owner-only (viewer-roles); sign an owner in.
    app.dependency_overrides[get_current_user] = lambda: {"username": "dev", "role": "owner"}
    app.include_router(mocknet_router, prefix="/api/v1/dev")
    app.dependency_overrides[get_asset_tag_registry] = lambda: AssetTagRegistry()
    app.dependency_overrides[get_mocknet_manager] = lambda: manager
    return app


def _stub_manager(result: dict) -> MagicMock:
    manager = MagicMock()
    manager.is_running = True
    manager.send_fleet_command = AsyncMock(return_value=result)
    return manager


def test_fleet_offline_returns_envelope() -> None:
    manager = _stub_manager({"success": True, "command": "fleet_offline", "affected": 7})
    client = TestClient(_make_app(manager))

    resp = client.post(
        "/api/v1/dev/mocknet/fleet/command",
        json={"command": "fleet_offline", "args": {}},
    )

    assert resp.status_code == 200
    body = resp.json()
    data = body["data"]
    assert data["success"] is True
    assert data["command"] == "fleet_offline"
    assert data["affected"] == 7
    manager.send_fleet_command.assert_awaited_once_with("fleet_offline", {})


def test_fleet_offline_with_auto_restore_passes_args() -> None:
    manager = _stub_manager(
        {
            "success": True,
            "command": "fleet_offline",
            "affected": 2,
            "auto_restore_after_seconds": 5.0,
        }
    )
    client = TestClient(_make_app(manager))

    resp = client.post(
        "/api/v1/dev/mocknet/fleet/command",
        json={"command": "fleet_offline", "args": {"auto_restore_after_seconds": 5}},
    )

    assert resp.status_code == 200
    manager.send_fleet_command.assert_awaited_once_with("fleet_offline", {"auto_restore_after_seconds": 5})


def test_unknown_command_rejected_with_422() -> None:
    manager = _stub_manager({"success": True})
    client = TestClient(_make_app(manager))

    resp = client.post(
        "/api/v1/dev/mocknet/fleet/command",
        json={"command": "set_online", "args": {}},
    )

    assert resp.status_code == 422  # Pydantic Literal rejection


def test_mocknet_not_running_raises_api_error_503() -> None:
    """When the manager is not running, the route raises ApiError(status=503).

    Calls the route function directly (mirroring
    ``test_reset_network_503_when_mocknet_unavailable``) because the isolated
    test app has no app-level ApiError exception handler installed to turn it
    into an HTTP 503 response.
    """
    import asyncio

    from src.api.routers.dev_mocknet_routes import send_fleet_command
    from src.api.schemas import MockNetFleetCommandRequest
    from src.infrastructure.errors import ApiError

    manager = MagicMock()
    manager.send_fleet_command = AsyncMock(side_effect=RuntimeError("MockNetwork not running"))
    request = MockNetFleetCommandRequest(command="fleet_online", args={})

    with pytest.raises(ApiError) as exc_info:
        asyncio.run(send_fleet_command(command=request, manager=manager))
    assert exc_info.value.status == 503
