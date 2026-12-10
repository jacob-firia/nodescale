# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Every route on the diagnostic and dev-wsbrd routers declares a minimum role.

Deny-by-default refuses any ``/api`` route that declares none, so a route added
here without a role would 403 for everyone. The diag lane is owner throughout,
declared on the router; the loopback lane registers the same bodies and must
stay role-free (it holds no credential). A pack's diagnostic routes are checked
in that pack's tests.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from src.api.authz.require import declared_min_role
from src.api.dependencies.auth_deps import get_current_user
from src.core.auth.exceptions import ForbiddenException
from src.core.auth.roles import Role

if TYPE_CHECKING:
    from fastapi.dependencies.models import Dependant

pytestmark = pytest.mark.unit


def _roles(dependant: Dependant) -> set[Role]:
    found: set[Role] = set()
    role = declared_min_role(dependant.call)
    if role is not None:
        found.add(role)
    for sub in dependant.dependencies:
        found |= _roles(sub)
    return found


def _route_roles(router: APIRouter) -> dict[str, set[Role]]:
    return {
        f"{method} {route.path}": _roles(route.dependant)
        for route in router.routes
        if isinstance(route, APIRoute)
        for method in sorted(route.methods)
    }


def _diag_router() -> APIRouter:
    from src.api.routers.diag_routes import router

    return router


def _dev_wsbrd_router() -> APIRouter:
    from src.api.routers.dev_wsbrd_routes import router

    return router


@pytest.mark.parametrize("build", [_diag_router, _dev_wsbrd_router])
def test_every_route_declares_exactly_one_role(build: Any) -> None:
    roles = _route_roles(build())
    assert roles, "router has no routes"
    undeclared = [key for key, found in roles.items() if not found]
    assert not undeclared, f"routes declaring no role: {undeclared}"
    conflicting = {key: found for key, found in roles.items() if len(found) > 1}
    assert not conflicting, f"routes declaring two roles: {conflicting}"


def test_the_diag_lane_is_owner_throughout() -> None:
    roles = _route_roles(_diag_router())
    assert len(roles) == 37
    assert {key: found for key, found in roles.items() if found != {Role.OWNER}} == {}


@pytest.mark.parametrize(
    "key",
    [
        "GET /api/v1/diag/node-cli/{query}",
        "GET /api/v1/diag/errors",
        "GET /api/v1/diag/version",
    ],
)
def test_key_diag_routes_are_owner(key: str) -> None:
    assert _route_roles(_diag_router())[key] == {Role.OWNER}


def test_dev_wsbrd_is_owner() -> None:
    assert _route_roles(_dev_wsbrd_router()) == {"POST /wsbrd": {Role.OWNER}}


def test_the_loopback_lane_declares_no_role() -> None:
    """Roles live on the admin router, never inside ``register_diag_routes``."""
    from src.api.routers.diag_routes import register_diag_routes

    bare = APIRouter(prefix="/api/internal/diag")
    register_diag_routes(bare)
    assert all(not found for found in _route_roles(bare).values())


def _diag_client(role: str) -> TestClient:
    from src.api.routers import diag_routes

    app = FastAPI()
    app.include_router(diag_routes.router)
    app.dependency_overrides[get_current_user] = lambda: {"username": "u", "role": role}
    return TestClient(app)


@pytest.mark.parametrize("role", ["viewer", "operator"])
def test_diag_refuses_below_owner(role: str) -> None:
    # A bare app has no 403 handler, so the gate's exception surfaces as raised.
    with pytest.raises(ForbiddenException):
        _diag_client(role).get("/api/v1/diag/version")


def test_diag_admits_owner() -> None:
    assert _diag_client("owner").get("/api/v1/diag/version").status_code == 200
