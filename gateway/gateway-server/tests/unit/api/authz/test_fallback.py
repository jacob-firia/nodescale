# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``refuse_undeclared``: deny-by-default for ``/api`` routes that declare no role.

A route refused only by deny-by-default says ``required_role: "owner"``, with
detail "This route declares no role".
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient

from src.api.authz.fallback import UNDECLARED_DETAIL, refuse_undeclared
from src.api.authz.require import min_role, require_role
from src.api.authz.route_roles import stamp_route_roles
from src.api.dependencies.auth_deps import get_current_user, require_admin
from src.core.auth.roles import Role
from tests.unit.api.authz._apps import bare_app, user_with

pytestmark = pytest.mark.unit

REQUIRE_VIEWER = require_role(Role.VIEWER)


def _app(user: dict[str, Any] | None, *, stamped: bool) -> FastAPI:
    app = bare_app(user)

    @app.get("/api/v1/undeclared")
    async def undeclared() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/v1/undeclared-but-signed-in")
    async def undeclared_user(_: dict[str, Any] = Depends(get_current_user)) -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/v1/declared")
    async def declared(_: dict[str, Any] = Depends(REQUIRE_VIEWER)) -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/v1/declared-decorator", dependencies=[min_role(Role.VIEWER)])
    async def declared_decorator() -> dict[str, bool]:
        return {"ok": True}

    router = APIRouter(prefix="/api/v1/routed", dependencies=[min_role(Role.VIEWER)])

    @router.get("/x")
    async def routed() -> dict[str, bool]:
        return {"ok": True}

    app.include_router(router)

    @app.get("/api/v1/admin", dependencies=[Depends(require_admin)])
    async def admin() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/health")
    async def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/internal/diag/x")
    async def diag() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/not-api")
    async def not_api() -> dict[str, bool]:
        return {"ok": True}

    if stamped:
        stamp_route_roles(app)
    return app


stamp_modes = pytest.mark.parametrize("stamped", [False, True], ids=["unstamped", "stamped"])


@stamp_modes
@pytest.mark.parametrize("held", ["viewer", "operator", "owner"])
def test_undeclared_api_route_is_refused(stamped: bool, held: str) -> None:
    response = TestClient(_app(user_with(held), stamped=stamped)).get("/api/v1/undeclared")
    assert response.status_code == 403
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    expected = {
        "type": "urn:problem-type:forbidden",
        "title": "Forbidden",
        "status": 403,
        "detail": UNDECLARED_DETAIL,
        "role": held,
        "required_role": "owner",
    }
    assert {key: body.get(key) for key in expected} == expected
    assert UNDECLARED_DETAIL == "This route declares no role"


@stamp_modes
def test_undeclared_route_needing_a_user_is_still_refused(stamped: bool) -> None:
    response = TestClient(_app(user_with("owner"), stamped=stamped)).get("/api/v1/undeclared-but-signed-in")
    assert response.status_code == 403
    assert response.json()["detail"] == UNDECLARED_DETAIL


@stamp_modes
def test_undeclared_route_without_a_user_omits_role(stamped: bool) -> None:
    response = TestClient(_app(None, stamped=stamped)).get("/api/v1/undeclared")
    assert response.status_code == 403
    body = response.json()
    assert body["required_role"] == "owner"
    assert "role" not in body


@stamp_modes
def test_legacy_user_role_on_undeclared_refusal(stamped: bool) -> None:
    body = TestClient(_app(user_with(is_admin=False), stamped=stamped)).get("/api/v1/undeclared").json()
    assert body["role"] == "operator"


@stamp_modes
@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/declared",
        "/api/v1/declared-decorator",
        "/api/v1/routed/x",
        "/api/v1/admin",
        "/api/health",
        "/api/internal/diag/x",
        "/not-api",
    ],
)
def test_declared_public_and_non_api_routes_pass(stamped: bool, path: str) -> None:
    response = TestClient(_app(user_with("owner"), stamped=stamped)).get(path)
    assert response.status_code == 200, response.text
    assert response.json() == {"ok": True}


@stamp_modes
@pytest.mark.parametrize("path", ["/api/health", "/api/internal/diag/x", "/not-api"])
def test_public_and_non_api_routes_pass_without_a_user(stamped: bool, path: str) -> None:
    assert TestClient(_app(None, stamped=stamped)).get(path).status_code == 200


@stamp_modes
def test_declared_route_judged_by_its_declaration(stamped: bool) -> None:
    client = TestClient(_app(user_with("viewer"), stamped=stamped))
    response = client.get("/api/v1/admin")
    assert response.status_code == 403
    body = response.json()
    assert body["required_role"] == "owner"
    assert body["detail"] == "This needs the owner role. You are signed in as viewer."


@stamp_modes
def test_declared_route_without_user_is_401(stamped: bool) -> None:
    assert TestClient(_app(None, stamped=stamped)).get("/api/v1/declared").status_code == 401


@stamp_modes
def test_a_hidden_undeclared_route_is_refused(stamped: bool) -> None:
    """A route left out of the schema is still an /api route, and still refused."""
    app = _app(user_with("owner"), stamped=False)

    @app.get("/api/v1/hidden-undeclared", include_in_schema=False)
    async def hidden_undeclared() -> dict[str, bool]:
        return {"ok": True}

    if stamped:
        stamp_route_roles(app)
    response = TestClient(app).get("/api/v1/hidden-undeclared")
    assert response.status_code == 403
    assert response.json()["detail"] == UNDECLARED_DETAIL


def test_unknown_path_is_404_not_403() -> None:
    assert TestClient(_app(user_with("owner"), stamped=True)).get("/api/v1/nope").status_code == 404


def test_route_added_after_stamp_is_still_judged() -> None:
    app = _app(user_with("owner"), stamped=True)

    @app.get("/api/v1/late")
    async def late() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/v1/late-declared", dependencies=[min_role(Role.VIEWER)])
    async def late_declared() -> dict[str, bool]:
        return {"ok": True}

    client = TestClient(app)
    assert client.get("/api/v1/late").status_code == 403
    assert client.get("/api/v1/late-declared").status_code == 200


def test_fallback_runs_before_route_dependencies() -> None:
    calls: list[str] = []

    async def side_effect() -> None:
        calls.append("ran")

    app = bare_app(user_with("owner"))

    @app.get("/api/v1/side", dependencies=[Depends(side_effect)])
    async def side() -> None:
        return None

    response = TestClient(app).get("/api/v1/side")
    assert response.status_code == 403
    assert calls == []


def test_bare_fastapi_app_installs_the_fallback() -> None:
    app = FastAPI(dependencies=[Depends(refuse_undeclared)])
    assert any(dep.dependency is refuse_undeclared for dep in app.router.dependencies)
