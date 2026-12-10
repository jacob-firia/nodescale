# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A firmware rollout or multicast campaign cannot start while the network is renamed.

From the first ``wisun name`` sent until the switch or a cancel, nodes hold
or are being sent a name the gateway does not use yet. A firmware update
reboots nodes onto whichever name they hold, and competes with the rename
for the mesh, so every start route answers 409 until the rename ends.
"""

from __future__ import annotations

from typing import Any, Optional
from unittest.mock import MagicMock

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_command_service, get_current_user
from src.core.gateway.exceptions import NetworkRenameActiveError
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit

ROLLOUT = ("/api/v1/firmware/rollouts", {"nodeIds": ["wp-aa"], "firmwareTargets": {"MAIN": "1.2.3"}})
MULTICAST = (
    "/api/v1/firmware/multicast/start",
    {"processor": "MAIN", "version": "1.2.3", "nodeIds": ["wp-aa"]},
)
UPDATE = (
    "/api/v1/firmware/multicast/update/start",
    {"targets": {"main": "1.2"}, "nodeIds": ["wp-aa"]},
)


class _Rename:
    def __init__(self, *, active: bool) -> None:
        self.active = active
        self.asked: list[str] = []

    def refuse_if_active(self, what: str) -> None:
        self.asked.append(what)
        if self.active:
            raise NetworkRenameActiveError(what)


def _app(rename: Optional[_Rename], commands: Any) -> FastAPI:
    from src.api.routers.firmware_multicast_routes import router as multicast_router
    from src.api.routers.firmware_multicast_update_routes import router as update_router
    from src.api.routers.firmware_rollout_routes import router as rollout_router

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    register_domain_exception_handlers(app)
    firmware = APIRouter(prefix="/api/v1/firmware")
    firmware.include_router(rollout_router)
    firmware.include_router(multicast_router)
    firmware.include_router(update_router)
    app.include_router(firmware)
    if rename is not None:
        app.state.network_rename = rename
    app.dependency_overrides[get_command_service] = lambda: commands
    app.dependency_overrides[get_current_user] = lambda: {"username": "admin", "display_name": "Admin"}
    return app


@pytest.mark.parametrize(
    ("route", "what"),
    [
        (ROLLOUT, "a firmware rollout"),
        (MULTICAST, "a multicast firmware broadcast"),
        (UPDATE, "a multicast update"),
    ],
)
def test_refused_with_409_while_a_rename_is_active(route: tuple[str, dict[str, Any]], what: str) -> None:
    commands = MagicMock()
    rename = _Rename(active=True)
    response = TestClient(_app(rename, commands)).post(route[0], json=route[1])
    assert response.status_code == 409
    body = response.json()
    assert body["type"] == "urn:problem-type:operation-in-progress"
    assert body["detail"].startswith(f"A network rename is running, so {what} cannot start.")
    commands.execute_command.assert_not_called()


@pytest.mark.parametrize("route", [ROLLOUT, MULTICAST, UPDATE])
def test_starts_when_no_rename_is_active(route: tuple[str, dict[str, Any]]) -> None:
    commands = MagicMock()
    rename = _Rename(active=False)
    TestClient(_app(rename, commands)).post(route[0], json=route[1])
    assert len(rename.asked) == 1
    commands.execute_command.assert_called_once()
