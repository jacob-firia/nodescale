# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The minimum role every firmware and OTA route declares.

The table below is the role table for firmware: reads are a viewer's; running a
rollout or a multicast campaign or update is an operator's, and so is uploading
an image (operators load the images they roll out), reading the site key that
signs them, deleting images and changing firmware settings. Nothing in firmware
needs the owner. A route added to a firmware router without a row here fails the
table test, so a new route has to choose its role on purpose.

The behaviour tests sign a user of each role into the real firmware router and
check that the role check runs before the handler: a role below the route's
gets 403 and the handler's dependencies are never reached.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from src.api.authz.require import declared_min_role
from src.api.dependencies import get_current_user
from src.core.auth.roles import Role
from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit

VIEW, OPER, OWN = Role.VIEWER, Role.OPERATOR, Role.OWNER

EXPECTED: dict[str, Role] = {
    "GET /api/v1/firmware/external-activity": VIEW,
    "DELETE /api/v1/firmware/{processor}/{version}": OPER,
    "GET /api/v1/firmware/multicast": VIEW,
    "GET /api/v1/firmware/multicast/devices": VIEW,
    "GET /api/v1/firmware/multicast/candidates": VIEW,
    "POST /api/v1/firmware/multicast/start": OPER,
    "POST /api/v1/firmware/multicast/pause": OPER,
    "POST /api/v1/firmware/multicast/resume": OPER,
    "POST /api/v1/firmware/multicast/stop": OPER,
    "GET /api/v1/firmware/multicast/update": VIEW,
    "GET /api/v1/firmware/multicast/update/devices": VIEW,
    "GET /api/v1/firmware/multicast/update/candidates": VIEW,
    "POST /api/v1/firmware/multicast/update/start": OPER,
    "POST /api/v1/firmware/multicast/update/pause": OPER,
    "POST /api/v1/firmware/multicast/update/resume": OPER,
    "POST /api/v1/firmware/multicast/update/apply-now": OPER,
    "POST /api/v1/firmware/multicast/update/cancel": OPER,
    "GET /api/v1/firmware/rollouts": VIEW,
    "POST /api/v1/firmware/rollouts": OPER,
    "GET /api/v1/firmware/rollouts/{rollout_id}": VIEW,
    "GET /api/v1/firmware/rollouts/{rollout_id}/devices": VIEW,
    "POST /api/v1/firmware/rollouts/{rollout_id}/pause": OPER,
    "POST /api/v1/firmware/rollouts/{rollout_id}/resume": OPER,
    "POST /api/v1/firmware/rollouts/{rollout_id}/approve-next-stage": OPER,
    "POST /api/v1/firmware/rollouts/{rollout_id}/retry-failed": OPER,
    "POST /api/v1/firmware/rollouts/{rollout_id}/cancel": OPER,
    "GET /api/v1/firmware/rollouts/{rollout_id}/events": VIEW,
    "POST /api/v1/firmware/rollouts/{rollout_id}/rollback": OPER,
    "GET /api/v1/firmware/settings": VIEW,
    "POST /api/v1/firmware/settings": OPER,
    "GET /api/v1/firmware/available": VIEW,
    "POST /api/v1/firmware/upload": OPER,
    "GET /api/v1/firmware/site-key": OPER,
    "GET /api/v1/firmware/targets": VIEW,
}


def _roles_of(route: APIRoute) -> set[Role]:
    """Every role the route declares, on the decorator, a parameter or the router."""
    found: set[Role] = set()
    stack = list(route.dependant.dependencies)
    while stack:
        dep = stack.pop()
        role = declared_min_role(dep.call)
        if role is not None:
            found.add(role)
        stack.extend(dep.dependencies)
    return found


def _firmware_routes() -> dict[str, APIRoute]:
    from src.api.routers import firmware_router

    app = FastAPI()
    app.include_router(firmware_router)
    return {
        f"{method} {route.path}": route
        for route in app.routes
        if isinstance(route, APIRoute)
        for method in route.methods
    }


def test_every_firmware_route_declares_exactly_the_role_the_contract_gives() -> None:
    routes = _firmware_routes()
    assert set(routes) == set(EXPECTED), "a firmware route was added or removed; give it a row here"
    declared = {key: _roles_of(route) for key, route in routes.items()}
    assert {key: roles for key, roles in declared.items() if len(roles) != 1} == {}
    assert {key: next(iter(roles)) for key, roles in declared.items()} == EXPECTED


def _client(role: Role) -> TestClient:
    from src.api.routers import firmware_router

    app = sign_in(FastAPI(), role)
    app.include_router(firmware_router)
    register_domain_exception_handlers(app)
    # No services are wired: a request the role check lets through fails later
    # (5xx), which tells a refusal (403) apart from an admission.
    return TestClient(app, raise_server_exceptions=False)


def _concrete(key: str) -> tuple[str, str]:
    method, path = key.split(" ", 1)
    path = path.replace("{processor}", "main").replace("{version}", "1.0").replace("{rollout_id}", "r-1")
    return method, path


@pytest.mark.parametrize("role", [VIEW, OPER, OWN], ids=lambda r: r.value)
def test_a_role_below_the_route_s_is_refused_with_403(role: Role) -> None:
    client = _client(role)
    for key, required in EXPECTED.items():
        method, path = _concrete(key)
        status = client.request(method, path, json={}).status_code
        if role.at_least(required):
            assert status != 403, f"{role.value} refused on {key}"
        else:
            assert status == 403, f"{role.value} let through on {key} (got {status})"


def test_a_legacy_user_without_a_role_reads_as_an_operator_on_the_image_library() -> None:
    """A pre-roles non-admin record reads as operator: rollouts, delete and settings too."""
    from src.api.routers import firmware_router

    app = FastAPI()
    app.include_router(firmware_router)
    register_domain_exception_handlers(app)
    legacy: dict[str, Any] = {"username": "regular", "is_admin": False}
    app.dependency_overrides[get_current_user] = lambda: legacy
    client = TestClient(app, raise_server_exceptions=False)

    assert client.post("/api/v1/firmware/rollouts/r-1/pause").status_code != 403
    assert client.delete("/api/v1/firmware/main/1.0").status_code != 403
    assert client.post("/api/v1/firmware/settings", json={}).status_code != 403
