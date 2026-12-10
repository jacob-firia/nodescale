# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``can``: the operations a role may call are exactly those whose declared role it meets."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from src.api.authz import X_MIN_ROLE, Role, allowed_operations, min_role, stamp_route_roles
from src.api.routers.auth_routes import router as auth_router
from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers
from tests.snapshots._route_roles import NON_GET_VIEWER


def _app() -> FastAPI:
    app = FastAPI()

    @app.get("/api/v1/read", dependencies=[min_role(Role.VIEWER)])
    async def read() -> None: ...

    @app.put("/api/v1/write", dependencies=[min_role(Role.OPERATOR)])
    async def write() -> None: ...

    @app.delete("/api/v1/users/{name}", dependencies=[min_role(Role.OWNER)])
    async def remove(name: str) -> None: ...

    @app.get("/api/v1/undeclared")
    async def undeclared() -> None: ...

    @app.get("/api/internal/diag", dependencies=[min_role(Role.VIEWER)], include_in_schema=False)
    async def internal() -> None: ...

    return app


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        (Role.VIEWER, ["GET /api/v1/read"]),
        (Role.OPERATOR, ["GET /api/v1/read", "PUT /api/v1/write"]),
        (Role.OWNER, ["DELETE /api/v1/users/{name}", "GET /api/v1/read", "PUT /api/v1/write"]),
    ],
)
def test_a_role_may_call_what_it_meets(role: Role, expected: list[str]) -> None:
    assert allowed_operations(_app().routes, role) == expected


@pytest.mark.parametrize("role", list(Role))
def test_can_equals_the_operations_whose_min_role_the_role_meets(role: Role) -> None:
    import src.composition.demo

    app = src.composition.demo.create_app()
    stamp_route_roles(app)
    from_schema = sorted(
        f"{method.upper()} {path}"
        for path, item in app.openapi()["paths"].items()
        for method, operation in item.items()
        if isinstance(operation, dict) and X_MIN_ROLE in operation and role.at_least(Role(operation[X_MIN_ROLE]))
    )
    assert allowed_operations(app.routes, role) == from_schema
    if role is Role.VIEWER:
        # A viewer reads, and writes only what NON_GET_VIEWER lists with its reason (their own password and agent key).
        own_account = {f"{method} {path}" for method, path in NON_GET_VIEWER}
        writes = [op for op in from_schema if not op.startswith("GET ")]
        assert sorted(writes) == sorted(own_account), "a viewer may only read, and write their own account"


def test_auth_me_lists_what_the_caller_may_call() -> None:
    app = FastAPI()
    register_domain_exception_handlers(app)
    user: dict[str, Any] = {"username": "vic", "role": "viewer"}

    @app.middleware("http")
    async def sign_in(request: Request, call_next: Any) -> Any:
        request.state.user = user
        return await call_next(request)

    app.include_router(auth_router)
    body = TestClient(app).get("/api/v1/auth/me").json()["data"]
    assert body["role"] == "viewer"
    assert body["can"] == ["GET /api/v1/auth/check/{role}", "GET /api/v1/auth/me"]
