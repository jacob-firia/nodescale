# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``GET /api/v1/auth/me`` and ``GET /api/v1/auth/check/{role}``.

The user payload carries the caller's role, and ``check/{role}`` answers whether
the caller holds at least that role (for a proxy in front of the gateway).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from fastapi.testclient import TestClient

from src.api.authz.route_roles import X_MIN_ROLE, stamp_route_roles
from src.api.dependencies.auth_deps import get_current_user
from src.api.routers.auth_routes import router
from tests.unit.api.authz._apps import bare_app, user_with

if TYPE_CHECKING:
    from fastapi import FastAPI

pytestmark = pytest.mark.unit

ROLES = ["viewer", "operator", "owner"]
RANK = {role: rank for rank, role in enumerate(ROLES)}


def _app(user: dict[str, Any] | None, *, override: bool = False) -> FastAPI:
    app = bare_app(None if override else user)
    app.include_router(router)
    if override and user is not None:
        app.dependency_overrides[get_current_user] = lambda: user
    stamp_route_roles(app)
    return app


def _data(response_json: dict[str, Any]) -> dict[str, Any]:
    data: dict[str, Any] = response_json["data"]
    return data


@pytest.mark.parametrize("override", [False, True], ids=["state", "override"])
@pytest.mark.parametrize(
    ("user", "role", "is_admin"),
    [
        (user_with("viewer"), "viewer", False),
        (user_with("operator"), "operator", False),
        (user_with("owner"), "owner", True),
        (user_with(is_admin=True), "owner", True),
        (user_with(is_admin=False), "operator", False),
        (user_with("viewer", is_admin=True), "viewer", False),
        (user_with("operator", is_admin=True), "operator", False),
    ],
)
def test_me_carries_role_and_consistent_is_admin(
    user: dict[str, Any], role: str, is_admin: bool, override: bool
) -> None:
    response = TestClient(_app(user, override=override)).get("/api/v1/auth/me")
    assert response.status_code == 200, response.text
    data = _data(response.json())
    assert data["role"] == role
    assert data["isAdmin"] is is_admin
    assert data["isAdmin"] is (data["role"] == "owner")
    assert data["username"] == "a@b.com"
    assert data["displayName"] == "a@b.com"


def test_me_401_without_user() -> None:
    assert TestClient(_app(None)).get("/api/v1/auth/me").status_code == 401


@pytest.mark.parametrize("held", ROLES)
@pytest.mark.parametrize("asked", ROLES)
def test_check_role(held: str, asked: str) -> None:
    response = TestClient(_app(user_with(held))).get(f"/api/v1/auth/check/{asked}")
    if RANK[held] >= RANK[asked]:
        assert response.status_code == 200, response.text
        data = _data(response.json())
        assert data["role"] == held
        assert data["requiredRole"] == asked
    else:
        assert response.status_code == 403
        assert response.headers["content-type"].startswith("application/problem+json")
        body = response.json()
        assert body["type"] == "urn:problem-type:forbidden"
        assert body["role"] == held
        assert body["required_role"] == asked
        if asked == "owner":
            assert body["detail"] == f"This needs the owner role. You are signed in as {held}."
        else:
            assert body["detail"] == f"This needs the {asked} role or higher. You are signed in as {held}."


@pytest.mark.parametrize(("is_admin", "status"), [(True, 200), (False, 403)])
def test_check_owner_legacy_user(is_admin: bool, status: int) -> None:
    response = TestClient(_app(user_with(is_admin=is_admin))).get("/api/v1/auth/check/owner")
    assert response.status_code == status


@pytest.mark.parametrize("bad", ["admin", "superuser", "OWNERS"])
def test_check_unknown_role_is_422(bad: str) -> None:
    assert TestClient(_app(user_with("owner"))).get(f"/api/v1/auth/check/{bad}").status_code == 422


def test_check_401_without_user() -> None:
    assert TestClient(_app(None)).get("/api/v1/auth/check/viewer").status_code == 401


def test_me_and_check_declare_viewer() -> None:
    paths = _app(user_with("viewer")).openapi()["paths"]
    assert paths["/api/v1/auth/me"]["get"][X_MIN_ROLE] == "viewer"
    assert paths["/api/v1/auth/check/{role}"]["get"][X_MIN_ROLE] == "viewer"
    assert X_MIN_ROLE not in paths["/api/v1/auth/login"]["post"]
    assert X_MIN_ROLE not in paths["/api/v1/auth/logout"]["post"]
    assert X_MIN_ROLE not in paths["/api/v1/auth/assert"]["post"]
