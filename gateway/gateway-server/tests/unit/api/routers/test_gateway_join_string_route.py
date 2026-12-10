# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""GET /api/v1/gateway/meshes/{radio}/join-string: a Thread mesh's join string, for an operator or the owner.

The string holds the network key, which no other route shows, so these pin
who may read it (an operator, or an admin, the gateway's owner role), that it is read from the
radio on every request, that nothing keeps it (no-store, no log line), and the
answers when there is none to give.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import APIRouter, FastAPI, Request
from fastapi.testclient import TestClient

from src.api.dependencies import get_meshes
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers
from src.mesh.border_router.contract import JoinDatasetUnavailableError
from src.mesh.border_router.radios import Mesh

pytestmark = pytest.mark.unit

DATASET = "0e080000000000010000051000112233445566778899aabbccddeeff"


def _client(*meshes: Mesh, user: dict[str, Any] | None = None) -> TestClient:
    from src.api.routers.gateway_mesh_routes import router as gateway_mesh_router

    app = FastAPI()
    app.add_exception_handler(ApiError, api_error_handler)
    register_domain_exception_handlers(app)
    gateway = APIRouter(prefix="/api/v1/gateway")
    gateway.include_router(gateway_mesh_router)
    app.include_router(gateway)
    app.dependency_overrides[get_meshes] = lambda: meshes
    signed_in = user if user is not None else {"username": "owner", "role": "owner"}

    # The real role check, reading the user the auth middleware would set.
    @app.middleware("http")
    async def _as_user(request: Request, call_next: Any) -> Any:
        request.state.user = signed_in
        return await call_next(request)

    return TestClient(app, raise_server_exceptions=False)


def _thread(join: Any) -> MagicMock:
    border_router = MagicMock()
    border_router.capabilities.technology = "thread"
    border_router.join_dataset = AsyncMock(
        **({"side_effect": join} if isinstance(join, Exception) else {"return_value": join})
    )
    return border_router


URL = "/api/v1/gateway/meshes/2p4ghz/join-string"


def test_the_owner_gets_the_string_and_the_commands_to_type() -> None:
    border_router = _thread(DATASET)
    response = _client(Mesh("2p4ghz", border_router)).get(URL)

    assert response.status_code == 200
    assert response.json()["data"] == {
        "mesh": "2p4ghz",
        "joinString": DATASET,
        "commands": ["net use thread", f"thread join {DATASET}", "sys reboot"],
    }
    assert response.headers["cache-control"] == "no-store"


def test_every_request_reads_the_radio_again() -> None:
    border_router = _thread(DATASET)
    client = _client(Mesh("2p4ghz", border_router))
    client.get(URL)
    client.get(URL)
    assert border_router.join_dataset.await_count == 2


@pytest.mark.parametrize(
    "user",
    [
        {"username": "viewer", "role": "viewer"},
    ],
)
def test_a_signed_in_viewer_is_refused(user: dict[str, Any]) -> None:
    border_router = _thread(DATASET)
    response = _client(Mesh("2p4ghz", border_router), user=user).get(URL)

    assert response.status_code == 403
    assert DATASET not in response.text
    border_router.join_dataset.assert_not_awaited()


@pytest.mark.parametrize(
    "user",
    [
        {"username": "legacy", "is_admin": False},
        {"username": "operator", "role": "operator"},
    ],
)
def test_an_operator_gets_the_string(user: dict[str, Any]) -> None:
    border_router = _thread(DATASET)
    response = _client(Mesh("2p4ghz", border_router), user=user).get(URL)

    assert response.status_code == 200
    assert response.json()["data"]["joinString"] == DATASET


def test_an_admin_user_passes_the_real_role_check() -> None:
    response = _client(Mesh("2p4ghz", _thread(DATASET)), user={"username": "owner", "is_admin": True}).get(URL)
    assert response.status_code == 200


def test_a_radio_running_no_mesh_is_404() -> None:
    assert _client(Mesh("2p4ghz", _thread(DATASET))).get("/api/v1/gateway/meshes/subghz/join-string").status_code == 404


def test_a_mesh_with_no_join_string_is_409() -> None:
    wisun = MagicMock()
    wisun.capabilities.technology = "wisun"
    wisun.join_dataset = AsyncMock(return_value=None)
    response = _client(Mesh("subghz", wisun)).get("/api/v1/gateway/meshes/subghz/join-string")
    assert response.status_code == 409


@pytest.mark.parametrize(("retryable", "status"), [(True, 503), (False, 409)])
def test_a_radio_that_cannot_give_it_now(retryable: bool, status: int) -> None:
    error = JoinDatasetUnavailableError("The Thread radio did not answer.", retryable=retryable)
    response = _client(Mesh("2p4ghz", _thread(error))).get(URL)
    assert response.status_code == status
    assert response.json()["detail"] == "The Thread radio did not answer."


def test_the_string_reaches_no_log_line(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("DEBUG")
    _client(Mesh("2p4ghz", _thread(DATASET))).get(URL)
    assert DATASET not in caplog.text
