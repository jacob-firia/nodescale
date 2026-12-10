# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``require_role`` / ``min_role``: role ordering, legacy users, the 403 and 401 bodies.

A route is checked where it declares its role; a refusal is a problem+json 403
that names the caller's role and the role the route needs.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from src.api.authz.require import declared_min_role, min_role, require_role
from src.api.dependencies.auth_deps import get_current_user, require_admin
from src.core.auth.roles import Role
from tests.unit.api.authz._apps import bare_app, user_with

pytestmark = pytest.mark.unit

ROLES = [Role.VIEWER, Role.OPERATOR, Role.OWNER]


def _app(user: dict[str, Any] | None):
    app = bare_app(user)

    for role in ROLES:
        dependency = require_role(role)

        async def handler(user: dict[str, Any] = Depends(dependency)) -> dict[str, Any]:
            return {"username": user["username"]}

        app.add_api_route(f"/api/v1/needs/{role.value}", handler, methods=["GET"])
    return app


@pytest.mark.parametrize("held", ROLES, ids=lambda r: r.value)
@pytest.mark.parametrize("minimum", ROLES, ids=lambda r: f"min-{r.value}")
def test_role_ordering(held: Role, minimum: Role) -> None:
    client = TestClient(_app(user_with(held.value)))
    response = client.get(f"/api/v1/needs/{minimum.value}")
    if held.rank >= minimum.rank:
        assert response.status_code == 200
        assert response.json() == {"username": "a@b.com"}
    else:
        assert response.status_code == 403
        body = response.json()
        assert body["role"] == held.value
        assert body["required_role"] == minimum.value


@pytest.mark.parametrize(
    ("is_admin", "owner_status", "operator_status"),
    [(True, 200, 200), (False, 403, 200)],
)
def test_legacy_is_admin_user(is_admin: bool, owner_status: int, operator_status: int) -> None:
    client = TestClient(_app(user_with(is_admin=is_admin)))
    assert client.get("/api/v1/needs/owner").status_code == owner_status
    assert client.get("/api/v1/needs/operator").status_code == operator_status
    if not is_admin:
        body = client.get("/api/v1/needs/owner").json()
        assert body["role"] == "operator"
        assert body["required_role"] == "owner"


def test_role_field_wins_over_legacy_flag() -> None:
    client = TestClient(_app(user_with("viewer", is_admin=True)))
    response = client.get("/api/v1/needs/operator")
    assert response.status_code == 403
    assert response.json()["role"] == "viewer"


def test_unknown_role_value_falls_back_to_legacy_flag() -> None:
    client = TestClient(_app(user_with("superuser", is_admin=False)))
    assert client.get("/api/v1/needs/operator").status_code == 200
    assert client.get("/api/v1/needs/owner").json()["role"] == "operator"


def test_403_body_matches_contract_for_operator() -> None:
    response = TestClient(_app(user_with("viewer"))).get("/api/v1/needs/operator")
    assert response.status_code == 403
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    expected = {
        "type": "urn:problem-type:forbidden",
        "title": "Forbidden",
        "status": 403,
        "detail": "This needs the operator role or higher. You are signed in as viewer.",
        "role": "viewer",
        "required_role": "operator",
    }
    assert {key: body[key] for key in expected} == expected


@pytest.mark.parametrize("held", ["viewer", "operator"])
def test_403_body_owner_wording(held: str) -> None:
    body = TestClient(_app(user_with(held))).get("/api/v1/needs/owner").json()
    assert body["detail"] == f"This needs the owner role. You are signed in as {held}."
    assert body["role"] == held
    assert body["required_role"] == "owner"
    assert body["type"] == "urn:problem-type:forbidden"


@pytest.mark.parametrize("minimum", ROLES, ids=lambda r: r.value)
def test_401_when_nobody_signed_in(minimum: Role) -> None:
    response = TestClient(_app(None)).get(f"/api/v1/needs/{minimum.value}")
    assert response.status_code == 401
    assert response.json()["type"] == "urn:problem-type:session-not-found"


def test_overriding_get_current_user_reaches_every_role_check() -> None:
    app = _app(None)
    app.dependency_overrides[get_current_user] = lambda: user_with("owner")
    client = TestClient(app)
    for role in ROLES:
        assert client.get(f"/api/v1/needs/{role.value}").status_code == 200


def test_require_role_is_cached_per_role() -> None:
    assert require_role(Role.OPERATOR) is require_role(Role.OPERATOR)
    assert require_role(Role.OPERATOR) is not require_role(Role.OWNER)
    assert min_role(Role.VIEWER).dependency is require_role(Role.VIEWER)


@pytest.mark.parametrize("role", ROLES, ids=lambda r: r.value)
def test_declared_min_role_reads_the_dependency(role: Role) -> None:
    assert declared_min_role(require_role(role)) is role


def test_declared_min_role_none_for_other_callables() -> None:
    assert declared_min_role(get_current_user) is None
    assert declared_min_role(object()) is None


def test_require_admin_declares_owner() -> None:
    assert declared_min_role(require_admin) is Role.OWNER


@pytest.mark.parametrize(
    ("user", "status"),
    [
        (user_with("owner"), 200),
        (user_with("operator"), 403),
        (user_with("viewer"), 403),
        (user_with(is_admin=True), 200),
        (user_with(is_admin=False), 403),
        (None, 401),
    ],
)
def test_require_admin_means_owner(user: dict[str, Any] | None, status: int) -> None:
    app = bare_app(user)

    @app.get("/api/v1/admin-only")
    async def admin_only(_: dict[str, Any] = Depends(require_admin)) -> dict[str, bool]:
        return {"ok": True}

    response = TestClient(app).get("/api/v1/admin-only")
    assert response.status_code == status
    if status == 403:
        assert response.json()["required_role"] == "owner"


def test_the_dependency_returns_the_user() -> None:
    user = user_with("viewer")
    app = bare_app(user)

    @app.get("/api/v1/me")
    async def me(who: dict[str, Any] = Depends(require_role(Role.VIEWER))) -> dict[str, Any]:
        return who

    assert TestClient(app).get("/api/v1/me").json() == user


def test_declared_min_role_none_for_a_lambda() -> None:
    assert declared_min_role(lambda: None) is None
