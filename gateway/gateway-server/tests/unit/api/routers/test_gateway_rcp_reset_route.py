# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""POST /api/v1/gateway/meshes/{radio}/rcp/reset restarts one of *this gateway's* border routers.

The route asks the mesh on the radio the path names for its border router's
RCP manager rather than building a wsbrd one itself: on a gateway whose border
router is not wsbrd, a hard-wired manager would restart the wrong container.
The body's ``mesh`` may repeat the path's radio; one that names another radio
is refused with 422.

Restarting the Wi-SUN mesh restarts wsbrd, so it passes the one gate every
wsbrd operation takes: while a size change or another reset holds it, the
reset is refused with 409 instead of stopping the radio under it. A Thread
mesh's radio is not wsbrd's, so its restart does not take the gate.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.authz import Role
from src.api.dependencies import get_meshes, get_wsbrd_gate
from src.core.gateway.use_cases.services.wsbrd_gate import WsbrdGate
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers
from src.mesh.border_router.radios import Mesh
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit


def _url(radio: str) -> str:
    return f"/api/v1/gateway/meshes/{radio}/rcp/reset"


RESET_OK = {"status": "success", "step": "complete", "service_status": "active", "duration": "1.0s"}


def _client(*meshes: Mesh, gate: WsbrdGate | None = None, role: Role = Role.OWNER) -> TestClient:
    from src.api.routers.gateway_mesh_routes import router as gateway_mesh_router

    app = sign_in(FastAPI(), role)
    app.add_exception_handler(ApiError, api_error_handler)
    register_domain_exception_handlers(app)
    gateway = APIRouter(prefix="/api/v1/gateway")
    gateway.include_router(gateway_mesh_router)
    app.include_router(gateway)
    app.dependency_overrides[get_meshes] = lambda: meshes
    held = gate if gate is not None else WsbrdGate()
    app.dependency_overrides[get_wsbrd_gate] = lambda: held
    return TestClient(app)


def _border_router(technology: str, rcp: Any = None) -> MagicMock:
    border_router = MagicMock()
    border_router.capabilities.technology = technology
    if rcp is not None:
        border_router.create_rcp_manager.return_value = rcp
    return border_router


def test_reset_goes_through_the_border_routers_rcp_manager() -> None:
    rcp = AsyncMock(**{"reset_rcp.return_value": RESET_OK})
    border_router = _border_router("wisun", rcp)

    response = _client(Mesh("subghz", border_router)).post(_url("subghz"), json={"confirm": True})

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "success"
    border_router.create_rcp_manager.assert_called_once()
    rcp.reset_rcp.assert_awaited_once()


def test_an_unconfirmed_reset_touches_nothing() -> None:
    gate = WsbrdGate()
    border_router = _border_router("wisun")
    response = _client(Mesh("subghz", border_router), gate=gate).post(_url("subghz"), json={"confirm": False})
    assert response.status_code == 400
    border_router.create_rcp_manager.assert_not_called()
    assert not gate.is_held()


def _two_meshes() -> tuple[Mesh, Mesh, Any]:
    rcp = AsyncMock(**{"reset_rcp.return_value": RESET_OK})
    return Mesh("subghz", _border_router("wisun")), Mesh("2p4ghz", _border_router("thread", rcp)), rcp


def test_the_radio_the_path_names_is_the_one_restarted() -> None:
    subghz, two4, rcp = _two_meshes()
    response = _client(subghz, two4).post(_url("2p4ghz"), json={"confirm": True})
    assert response.status_code == 200
    rcp.reset_rcp.assert_awaited_once()
    subghz.adapter.create_rcp_manager.assert_not_called()


def test_a_body_mesh_that_repeats_the_path_is_accepted() -> None:
    subghz, two4, rcp = _two_meshes()
    response = _client(subghz, two4).post(_url("2p4ghz"), json={"confirm": True, "mesh": "2p4ghz"})
    assert response.status_code == 200
    rcp.reset_rcp.assert_awaited_once()


def test_a_body_mesh_that_names_another_radio_is_422_and_restarts_nothing() -> None:
    subghz, two4, rcp = _two_meshes()
    response = _client(subghz, two4).post(_url("2p4ghz"), json={"confirm": True, "mesh": "subghz"})
    assert response.status_code == 422
    rcp.reset_rcp.assert_not_awaited()
    subghz.adapter.create_rcp_manager.assert_not_called()
    two4.adapter.create_rcp_manager.assert_not_called()


def test_a_radio_running_no_mesh_is_not_found() -> None:
    border_router = _border_router("wisun")
    response = _client(Mesh("subghz", border_router)).post(_url("2p4ghz"), json={"confirm": True})
    assert response.status_code == 404
    assert response.json()["type"] == "urn:problem-type:mesh-not-found"
    border_router.create_rcp_manager.assert_not_called()


def test_the_role_is_checked_before_the_radio() -> None:
    """A viewer is refused with 403 whatever radio the path names, never told 404 first."""
    border_router = _border_router("wisun")
    response = _client(Mesh("subghz", border_router), role=Role.VIEWER).post(_url("x"), json={"confirm": True})
    assert response.status_code == 403
    border_router.create_rcp_manager.assert_not_called()


def test_the_wisun_reset_holds_the_wsbrd_gate() -> None:
    gate = WsbrdGate()
    holders: list[Any] = []

    async def reset() -> dict[str, Any]:
        holders.append(gate.holder)
        return RESET_OK

    rcp = AsyncMock()
    rcp.reset_rcp.side_effect = reset

    response = _client(Mesh("subghz", _border_router("wisun", rcp)), gate=gate).post(
        _url("subghz"), json={"confirm": True}
    )

    assert response.status_code == 200
    assert holders == ["an RCP network reset"]
    assert not gate.is_held()


def test_the_wisun_reset_refuses_with_409_while_another_operation_holds_the_gate() -> None:
    gate = WsbrdGate()
    rcp = AsyncMock()
    client = _client(Mesh("subghz", _border_router("wisun", rcp)), gate=gate)
    with client:
        client.portal.call(gate.acquire, "a network size change")  # type: ignore[union-attr]
        response = client.post(_url("subghz"), json={"confirm": True})

    assert response.status_code == 409
    body = response.json()
    assert body["type"] == "urn:problem-type:operation-in-progress"
    assert "a network size change" in body["detail"]
    rcp.reset_rcp.assert_not_called()


def test_a_thread_reset_does_not_wait_for_the_wsbrd_gate() -> None:
    gate = WsbrdGate()
    rcp = AsyncMock(**{"reset_rcp.return_value": RESET_OK})
    client = _client(Mesh("2p4ghz", _border_router("thread", rcp)), gate=gate)
    with client:
        client.portal.call(gate.acquire, "a network size change")  # type: ignore[union-attr]
        response = client.post(_url("2p4ghz"), json={"confirm": True})

    assert response.status_code == 200
    rcp.reset_rcp.assert_awaited_once()
