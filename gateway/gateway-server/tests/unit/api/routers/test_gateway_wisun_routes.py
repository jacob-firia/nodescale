# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the Wi-SUN network routes.

GET /meshes/{radio}/network reads the card; PUT /meshes/{radio}/network/size
and POST /meshes/{radio}/network/start|restart start background operations.
The operations runner is a fake here -- its behaviour is tested on its own --
so these check the HTTP contract: who may call, the radio the path names, the
confirmation, the status codes and the problem types.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Optional
from unittest.mock import MagicMock

import pytest
from fastapi import APIRouter, FastAPI, Request
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from src.api.dependencies import (
    get_current_user,
    get_meshes,
    get_network_rename,
    get_wisun_network_sources,
    get_wisun_operations,
)
from src.core.gateway.exceptions import WisunPreconditionError, WsbrdBusyError
from src.core.gateway.ports import RadioInspection, WsbrdConfigRead
from src.core.gateway.rules.build_wisun_network_view import ALL_WISUN_ACTIONS
from src.core.gateway.use_cases.queries.get_wisun_network import WisunNetworkSources
from src.core.gateway.use_cases.schemas.gateway_schemas import WisunOperationStep, WisunOperationView
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers
from src.mesh.border_router.radios import Mesh

pytestmark = pytest.mark.unit


@dataclass
class _Files:
    config: WsbrdConfigRead

    def read_config(self) -> WsbrdConfigRead:
        return self.config

    def read_br_info(self) -> Optional[str]:
        return "network_name = Lab\\x2dNet\\x2d3\n"


class _Radio:
    def __init__(self, status: str) -> None:
        self._status = status

    async def inspect(self) -> Optional[RadioInspection]:
        return RadioInspection(status=self._status, restarting=False, restart_count=0, started_at=None, exit_code=0)


@dataclass(frozen=True)
class _Running:
    network_name: Optional[str] = "Lab-Net-3"
    size: Optional[str] = "MEDIUM"


def _sources(config: WsbrdConfigRead, status: str = "running") -> WisunNetworkSources:
    async def read_running() -> Optional[_Running]:
        return _Running() if status == "running" else None

    return WisunNetworkSources(files=_Files(config), radio=_Radio(status), read_running=read_running)


_OK = WsbrdConfigRead(status="ok", text="network_name = Lab-Net-3\nsize = MEDIUM\n")

ADMIN = {"username": "admin", "is_admin": True}
VIEWER = {"username": "viewer", "role": "viewer"}


def _operation(*, running: bool = True) -> WisunOperationView:
    return WisunOperationView(
        id="op-1",
        kind="size_change",
        step="restart" if running else None,
        steps=[
            WisunOperationStep(id="save", label="Saved Large in the gateway settings (backup kept)", state="done"),
            WisunOperationStep(id="restart", label="Restarting the mesh radio", state="active" if running else "done"),
        ],
        progress=50 if running else 100,
        started_at=datetime(2026, 10, 7, 9, 0, tzinfo=UTC),
        finished_at=None if running else datetime(2026, 10, 7, 9, 1, tzinfo=UTC),
        result=None if running else "applied",
        tone=None if running else "success",
        headline=None if running else "Network size changed to Large",
        detail=None,
        error=None,
    )


class _Operations:
    """Stands in for WisunOperations: answers with what it was given, and records calls."""

    def __init__(self, *, started: Optional[WisunOperationView] = None, raises: Optional[Exception] = None) -> None:
        self.started = started
        self.raises = raises
        self.calls: list[tuple[str, ...]] = []
        self.op: Optional[WisunOperationView] = None

    def current(self) -> Optional[WisunOperationView]:
        return self.op

    async def _answer(self, *call: str) -> Optional[WisunOperationView]:
        self.calls.append(call)
        if self.raises is not None:
            raise self.raises
        return self.started

    async def start_size_change(self, size: str) -> Optional[WisunOperationView]:
        return await self._answer("size", size)

    async def start_radio(self) -> Optional[WisunOperationView]:
        return await self._answer("start")

    async def restart_radio(self) -> Optional[WisunOperationView]:
        return await self._answer("restart")


def _mesh(radio: str, technology: str) -> Mesh:
    border_router = MagicMock()
    border_router.capabilities.technology = technology
    return Mesh(radio, border_router)  # type: ignore[arg-type]


#: The gateway these tests run: one Wi-SUN mesh, on the sub-GHz radio.
_WISUN_ONLY = (_mesh("subghz", "wisun"),)


class _NoRename:
    """No network rename running: the card offers its buttons."""

    def is_active(self) -> bool:
        return False


def _make_app(
    sources: WisunNetworkSources,
    user: Optional[dict[str, Any]],
    operations: Optional[_Operations] = None,
    meshes: tuple[Mesh, ...] = _WISUN_ONLY,
) -> FastAPI:
    from src.api.routers.gateway_wisun_routes import router as gateway_wisun_router

    app = FastAPI()
    app.add_exception_handler(ApiError, api_error_handler)
    register_domain_exception_handlers(app)
    gateway = APIRouter(prefix="/api/v1/gateway")
    gateway.include_router(gateway_wisun_router)
    app.include_router(gateway)

    @app.middleware("http")
    async def _signed_in(request: Request, call_next: Any) -> Any:
        # What AuthMiddleware does: the role check reads the user from here.
        request.state.user = user
        return await call_next(request)

    ops = operations if operations is not None else _Operations()
    app.dependency_overrides[get_wisun_network_sources] = lambda: sources
    app.dependency_overrides[get_wisun_operations] = lambda: ops
    app.dependency_overrides[get_network_rename] = _NoRename
    app.dependency_overrides[get_meshes] = lambda: meshes
    if user is not None:
        app.dependency_overrides[get_current_user] = lambda: user
    return app


def test_returns_the_view_in_the_envelope() -> None:
    client = TestClient(_make_app(_sources(_OK), {"username": "admin", "is_admin": True}))
    response = client.get("/api/v1/gateway/meshes/subghz/network")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["available"] is True
    assert data["name"] == {"configured": "Lab-Net-3", "running": "Lab-Net-3", "stored": "Lab-Net-3", "note": None}
    assert data["size"]["label"] == "Medium · 100 to 1,000 devices"
    assert data["radio"] == "running"
    assert data["notice"] == {"verdict": "none", "tone": "none", "headline": None, "detail": None, "actions": []}
    assert data["configProblem"] is None
    assert data["canEdit"] is True
    assert data["operation"] is None
    assert [o["value"] for o in data["size"]["options"]] == ["SMALL", "MEDIUM", "LARGE"]


def test_a_viewer_can_read_but_not_edit() -> None:
    client = TestClient(_make_app(_sources(_OK), VIEWER))
    response = client.get("/api/v1/gateway/meshes/subghz/network")
    assert response.status_code == 200
    assert response.json()["data"]["canEdit"] is False


OPERATOR = {"username": "operator", "role": "operator"}


def test_an_operator_may_edit_and_rename() -> None:
    client = TestClient(_make_app(_sources(_OK), OPERATOR))
    data = client.get("/api/v1/gateway/meshes/subghz/network").json()["data"]
    assert (data["canEdit"], data["canRename"]) == (True, True)


def test_an_operator_is_offered_rename_and_a_radio_start() -> None:
    edited = WsbrdConfigRead(status="ok", text="network_name = Lab-Net-5\nsize = MEDIUM\n")
    renamed = (
        TestClient(_make_app(_sources(edited), OPERATOR)).get("/api/v1/gateway/meshes/subghz/network").json()["data"]
    )
    assert renamed["notice"]["actions"] == [{"id": "rename_network", "label": "Rename network…"}]
    stopped = (
        TestClient(_make_app(_sources(_OK, status="exited"), OPERATOR))
        .get("/api/v1/gateway/meshes/subghz/network")
        .json()
    )
    assert stopped["data"]["notice"]["verdict"] == "radio_stopped"
    assert [a["id"] for a in stopped["data"]["notice"]["actions"]] == ["start_radio"]


def test_a_viewer_is_offered_no_buttons() -> None:
    edited = WsbrdConfigRead(status="ok", text="network_name = Lab-Net-5\nsize = MEDIUM\n")
    viewer = {"username": "viewer", "role": "viewer"}
    data = TestClient(_make_app(_sources(edited), viewer)).get("/api/v1/gateway/meshes/subghz/network").json()["data"]
    assert (data["canEdit"], data["canRename"]) == (False, False)
    assert data["notice"]["actions"] == []


def test_without_a_session_it_is_refused() -> None:
    client = TestClient(_make_app(_sources(_OK), None))
    assert client.get("/api/v1/gateway/meshes/subghz/network").status_code == 401


def test_a_missing_mount_is_a_200_saying_not_available() -> None:
    client = TestClient(
        _make_app(_sources(WsbrdConfigRead(status="not_mounted")), {"username": "admin", "is_admin": True})
    )
    response = client.get("/api/v1/gateway/meshes/subghz/network")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["available"] is False
    assert data["unavailableReason"] == "config_not_mounted"
    assert data["notice"]["verdict"] == "settings_unavailable"


def test_a_stopped_radio_offers_start() -> None:
    client = TestClient(_make_app(_sources(_OK, status="exited"), ADMIN))
    notice = client.get("/api/v1/gateway/meshes/subghz/network").json()["data"]["notice"]
    assert notice["verdict"] == "radio_stopped"
    assert [a["id"] for a in notice["actions"]] == ["start_radio"]


def test_a_name_edited_by_hand_offers_rename() -> None:
    """The running radio still uses Lab-Net-3; renaming is how the hand edit is applied safely."""
    edited = WsbrdConfigRead(status="ok", text="network_name = Lab-Net-5\nsize = MEDIUM\n")
    client = TestClient(_make_app(_sources(edited), ADMIN))
    notice = client.get("/api/v1/gateway/meshes/subghz/network").json()["data"]["notice"]
    assert notice["verdict"] == "name_changed_outside"
    assert notice["actions"] == [{"id": "rename_network", "label": "Rename network…"}]


def test_a_running_operation_is_returned_and_the_notice_offers_no_buttons() -> None:
    ops = _Operations()
    ops.op = _operation(running=True)
    client = TestClient(_make_app(_sources(_OK, status="exited"), ADMIN, ops))
    data = client.get("/api/v1/gateway/meshes/subghz/network").json()["data"]
    assert data["operation"]["id"] == "op-1"
    assert data["operation"]["step"] == "restart"
    assert data["operation"]["steps"][1] == {"id": "restart", "label": "Restarting the mesh radio", "state": "active"}
    assert data["notice"]["verdict"] == "radio_stopped"
    assert data["notice"]["actions"] == []


def test_a_finished_operation_leaves_the_buttons() -> None:
    ops = _Operations()
    ops.op = _operation(running=False)
    client = TestClient(_make_app(_sources(_OK, status="exited"), ADMIN, ops))
    data = client.get("/api/v1/gateway/meshes/subghz/network").json()["data"]
    assert data["operation"]["result"] == "applied"
    assert [a["id"] for a in data["notice"]["actions"]] == ["start_radio"]


def test_every_registered_action_names_a_route_on_this_router() -> None:
    """An action may be offered only once the route that performs it is mounted."""
    from src.api.routers.gateway_wisun_routes import NETWORK_ACTION_ROUTES, router

    mounted = {
        (method, route.path) for route in router.routes if isinstance(route, APIRoute) for method in route.methods
    }
    for action, path in NETWORK_ACTION_ROUTES.items():
        assert action in ALL_WISUN_ACTIONS
        assert ("POST", path) in mounted, f"{action} is offered but POST {path} is not mounted"


# ── The routes that start operations ──────────────────────────────────────

_WRITES = [
    ("PUT", "/api/v1/gateway/meshes/subghz/network/size", {"size": "LARGE"}, ("size", "LARGE")),
    ("POST", "/api/v1/gateway/meshes/subghz/network/start", {}, ("start",)),
    ("POST", "/api/v1/gateway/meshes/subghz/network/restart", {}, ("restart",)),
]


@pytest.mark.parametrize(("method", "path", "body", "call"), _WRITES)
def test_starts_the_operation_and_answers_202(method: str, path: str, body: dict[str, Any], call: tuple[str]) -> None:
    ops = _Operations(started=_operation())
    client = TestClient(_make_app(_sources(_OK), ADMIN, ops))
    response = client.request(method, path, json={**body, "confirm": True})
    assert response.status_code == 202
    data = response.json()["data"]
    assert data["operation"]["id"] == "op-1"
    assert data["message"] is None
    assert ops.calls == [call]


@pytest.mark.parametrize(("method", "path", "body", "call"), _WRITES)
def test_an_operator_starts_the_operation_too(method: str, path: str, body: dict[str, Any], call: tuple[str]) -> None:
    ops = _Operations(started=_operation())
    client = TestClient(_make_app(_sources(_OK), OPERATOR, ops))
    assert client.request(method, path, json={**body, "confirm": True}).status_code == 202
    assert ops.calls == [call]


@pytest.mark.parametrize(("method", "path", "body", "call"), _WRITES)
def test_without_confirm_it_is_400_and_nothing_starts(
    method: str, path: str, body: dict[str, Any], call: tuple[str]
) -> None:
    del call
    ops = _Operations(started=_operation())
    client = TestClient(_make_app(_sources(_OK), ADMIN, ops))
    response = client.request(method, path, json={**body, "confirm": False})
    assert response.status_code == 400
    assert response.json()["type"] == "urn:problem-type:confirmation-required"
    assert ops.calls == []


@pytest.mark.parametrize(("method", "path", "body", "call"), _WRITES)
def test_a_viewer_is_refused_403(method: str, path: str, body: dict[str, Any], call: tuple[str]) -> None:
    del call
    ops = _Operations(started=_operation())
    client = TestClient(_make_app(_sources(_OK), VIEWER, ops))
    assert client.request(method, path, json={**body, "confirm": True}).status_code == 403
    assert ops.calls == []


@pytest.mark.parametrize(("method", "path", "body", "call"), _WRITES)
def test_a_held_gate_is_409_operation_in_progress(
    method: str, path: str, body: dict[str, Any], call: tuple[str]
) -> None:
    del call
    ops = _Operations(raises=WsbrdBusyError("a network size change"))
    client = TestClient(_make_app(_sources(_OK), ADMIN, ops))
    response = client.request(method, path, json={**body, "confirm": True})
    assert response.status_code == 409
    assert response.json()["type"] == "urn:problem-type:operation-in-progress"


def test_a_failed_check_is_409_with_the_operators_text() -> None:
    text = "The gateway server cannot write to the radio's config folder, so it cannot change the size."
    ops = _Operations(raises=WisunPreconditionError(text))
    client = TestClient(_make_app(_sources(_OK), ADMIN, ops))
    response = client.put("/api/v1/gateway/meshes/subghz/network/size", json={"size": "LARGE", "confirm": True})
    assert response.status_code == 409
    body = response.json()
    assert body["type"] == "urn:problem-type:wisun-precondition-failed"
    assert body["detail"] == text


def test_nothing_to_do_is_200_with_a_message() -> None:
    ops = _Operations(started=None)
    client = TestClient(_make_app(_sources(_OK), ADMIN, ops))
    response = client.put("/api/v1/gateway/meshes/subghz/network/size", json={"size": "MEDIUM", "confirm": True})
    assert response.status_code == 200
    assert response.json()["data"] == {
        "operation": None,
        "message": "The network already has that size saved and in use.",
    }


@pytest.mark.parametrize("size", ["AUTO", "XLARGE", "CERT", "l", "HUGE"])
def test_only_the_three_offered_sizes_are_accepted(size: str) -> None:
    ops = _Operations(started=_operation())
    client = TestClient(_make_app(_sources(_OK), ADMIN, ops))
    assert (
        client.put("/api/v1/gateway/meshes/subghz/network/size", json={"size": size, "confirm": True}).status_code
        == 422
    )
    assert ops.calls == []


# ── The radio the path names ──────────────────────────────────────────────

_ROUTES = [("GET", "/api/v1/gateway/meshes/{radio}/network", None)] + [
    (method, path.replace("subghz", "{radio}"), {**body, "confirm": True}) for method, path, body, _ in _WRITES
]


@pytest.mark.parametrize(("method", "path", "body"), _ROUTES)
def test_a_radio_running_no_mesh_is_404_and_nothing_starts(method: str, path: str, body: dict[str, Any] | None) -> None:
    ops = _Operations(started=_operation())
    client = TestClient(_make_app(_sources(_OK), ADMIN, ops))
    response = client.request(method, path.format(radio="2p4ghz"), json=body)
    assert response.status_code == 404
    assert response.json()["type"] == "urn:problem-type:mesh-not-found"
    assert ops.calls == []


@pytest.mark.parametrize(("method", "path", "body"), _ROUTES)
def test_a_thread_radio_is_409_unsupported_and_nothing_starts(
    method: str, path: str, body: dict[str, Any] | None
) -> None:
    ops = _Operations(started=_operation())
    meshes = (*_WISUN_ONLY, _mesh("2p4ghz", "thread"))
    client = TestClient(_make_app(_sources(_OK), ADMIN, ops, meshes))
    response = client.request(method, path.format(radio="2p4ghz"), json=body)
    assert response.status_code == 409
    assert response.json()["type"] == "urn:problem-type:mesh-operation-unsupported"
    assert ops.calls == []


@pytest.mark.parametrize(("method", "path", "body"), _ROUTES[1:])
def test_the_role_is_checked_before_the_radio(method: str, path: str, body: dict[str, Any]) -> None:
    """A viewer is refused a write with 403 whatever radio the path names, never told 404 first."""
    ops = _Operations(started=_operation())
    client = TestClient(_make_app(_sources(_OK), VIEWER, ops))
    assert client.request(method, path.format(radio="x"), json=body).status_code == 403
    assert ops.calls == []


def test_the_wisun_mesh_is_served_on_whichever_radio_runs_it() -> None:
    meshes = (_mesh("subghz", "thread"), _mesh("2p4ghz", "wisun"))
    client = TestClient(_make_app(_sources(_OK), ADMIN, meshes=meshes))
    assert client.get("/api/v1/gateway/meshes/2p4ghz/network").status_code == 200
    assert client.get("/api/v1/gateway/meshes/subghz/network").status_code == 409
