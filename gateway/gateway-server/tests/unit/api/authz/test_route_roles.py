# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``route_min_role`` / ``stamp_route_roles``: the three declaration styles, ``x-min-role``, conflicts.

Each route is judged by the role it declares, and the startup pass writes that
role into OpenAPI as ``x-min-role``.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.routing import APIRoute

from src.api.authz.require import min_role, require_role
from src.api.authz.route_roles import (
    X_MIN_ROLE,
    RouteRoleConflictError,
    is_guarded_api_path,
    route_min_role,
    stamp_route_roles,
    undeclared_api_routes,
)
from src.api.dependencies.auth_deps import get_current_user, require_admin
from src.core.auth.roles import Role
from tests.unit.api.authz._apps import bare_app

pytestmark = pytest.mark.unit

REQUIRE_OPERATOR = require_role(Role.OPERATOR)


def _declaring_app() -> FastAPI:
    app = bare_app()

    @app.get("/api/v1/param")
    async def by_param(user: dict[str, Any] = Depends(REQUIRE_OPERATOR)) -> dict[str, Any]:
        return user

    @app.post("/api/v1/decorator", dependencies=[min_role(Role.OWNER)])
    async def by_decorator() -> dict[str, bool]:
        return {"ok": True}

    router = APIRouter(prefix="/api/v1/routed", dependencies=[min_role(Role.VIEWER)])

    @router.get("/a")
    async def routed_a() -> dict[str, bool]:
        return {"ok": True}

    @router.get("/b")
    async def routed_b(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        return user

    app.include_router(router)

    @app.delete("/api/v1/admin", dependencies=[Depends(require_admin)])
    async def by_admin() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/v1/nested")
    async def nested(user: dict[str, Any] = Depends(_nested_operator)) -> dict[str, Any]:
        return user

    @app.get("/api/v1/undeclared")
    async def undeclared() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/health")
    async def health() -> dict[str, bool]:
        return {"ok": True}

    return app


async def _nested_operator(user: dict[str, Any] = Depends(REQUIRE_OPERATOR)) -> dict[str, Any]:
    return user


def _route(app: FastAPI, path: str) -> APIRoute:
    return next(r for r in app.routes if isinstance(r, APIRoute) and r.path == path)


EXPECTED = [
    ("/api/v1/param", "get", Role.OPERATOR),
    ("/api/v1/decorator", "post", Role.OWNER),
    ("/api/v1/routed/a", "get", Role.VIEWER),
    ("/api/v1/routed/b", "get", Role.VIEWER),
    ("/api/v1/admin", "delete", Role.OWNER),
    ("/api/v1/nested", "get", Role.OPERATOR),
]


@pytest.mark.parametrize(("path", "method", "role"), EXPECTED)
def test_route_min_role_detects_each_declaration_style(path: str, method: str, role: Role) -> None:
    assert route_min_role(_route(_declaring_app(), path)) is role


@pytest.mark.parametrize("path", ["/api/v1/undeclared", "/api/health"])
def test_route_min_role_none_when_nothing_declared(path: str) -> None:
    assert route_min_role(_route(_declaring_app(), path)) is None


@pytest.mark.parametrize(("path", "method", "role"), EXPECTED)
def test_stamp_writes_x_min_role_into_openapi(path: str, method: str, role: Role) -> None:
    app = _declaring_app()
    stamp_route_roles(app)
    operation = app.openapi()["paths"][path][method]
    assert operation[X_MIN_ROLE] == role.value


def test_stamp_leaves_undeclared_routes_unmarked() -> None:
    app = _declaring_app()
    stamp_route_roles(app)
    paths = app.openapi()["paths"]
    assert X_MIN_ROLE not in paths["/api/v1/undeclared"]["get"]
    assert X_MIN_ROLE not in paths["/api/health"]["get"]


def test_stamp_discards_a_schema_built_before_it() -> None:
    app = _declaring_app()
    assert X_MIN_ROLE not in app.openapi()["paths"]["/api/v1/param"]["get"]
    stamp_route_roles(app)
    assert app.openapi()["paths"]["/api/v1/param"]["get"][X_MIN_ROLE] == "operator"


def test_stamp_keeps_existing_openapi_extra() -> None:
    app = bare_app()

    @app.get("/api/v1/extra", dependencies=[min_role(Role.VIEWER)], openapi_extra={"x-other": 1})
    async def extra() -> None:
        return None

    stamp_route_roles(app)
    operation = app.openapi()["paths"]["/api/v1/extra"]["get"]
    assert operation["x-other"] == 1
    assert operation[X_MIN_ROLE] == "viewer"


def test_stamp_returns_and_stores_roles_by_route_id() -> None:
    app = _declaring_app()
    roles = stamp_route_roles(app)
    assert app.state.route_roles is roles
    api_routes = [r for r in app.routes if isinstance(r, APIRoute)]
    assert set(roles) == {id(r) for r in api_routes}
    for route in api_routes:
        assert roles[id(route)] is route_min_role(route)


def test_same_role_declared_twice_is_not_a_conflict() -> None:
    app = bare_app()

    @app.get("/api/v1/twice", dependencies=[min_role(Role.OWNER)])
    async def twice(_: dict[str, Any] = Depends(require_admin)) -> None:
        return None

    assert route_min_role(_route(app, "/api/v1/twice")) is Role.OWNER
    stamp_route_roles(app)


def _conflicting_app() -> FastAPI:
    app = bare_app()
    router = APIRouter(dependencies=[min_role(Role.OWNER)])

    @router.post("/api/v1/conflict")
    async def conflict(user: dict[str, Any] = Depends(REQUIRE_OPERATOR)) -> dict[str, Any]:
        return user

    app.include_router(router)
    return app


def test_conflict_raises_in_route_min_role() -> None:
    app = _conflicting_app()
    with pytest.raises(RouteRoleConflictError, match=r"POST /api/v1/conflict .*operator, owner"):
        route_min_role(_route(app, "/api/v1/conflict"))


def test_conflict_stops_stamp() -> None:
    with pytest.raises(RouteRoleConflictError):
        stamp_route_roles(_conflicting_app())


def test_decorator_and_param_conflict() -> None:
    app = bare_app()

    @app.get("/api/v1/c2", dependencies=[min_role(Role.VIEWER)])
    async def c2(_: dict[str, Any] = Depends(require_admin)) -> None:
        return None

    with pytest.raises(RouteRoleConflictError):
        stamp_route_roles(app)


@pytest.mark.parametrize(
    ("path", "guarded"),
    [
        ("/api", True),
        ("/api/v1/anything", True),
        ("/api/v1/auth/me", True),
        ("/api/health", False),
        ("/api/v1/auth/login", False),
        ("/api/internal/diag/x", False),
        ("/apiary", False),
        ("/", False),
        ("/static/app.js", False),
    ],
)
def test_is_guarded_api_path(path: str, guarded: bool) -> None:
    assert is_guarded_api_path(path) is guarded


def test_undeclared_api_routes_lists_only_guarded_undeclared() -> None:
    app = _declaring_app()

    @app.api_route("/api/v1/multi", methods=["GET", "PUT"])
    async def multi() -> None:
        return None

    @app.get("/not-api")
    async def not_api() -> None:
        return None

    assert undeclared_api_routes(app) == [
        "GET /api/v1/multi",
        "GET /api/v1/undeclared",
        "PUT /api/v1/multi",
    ]
