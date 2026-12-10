# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""GET /api/v1/auth/check/owner: the owner-only probe a reverse proxy asks before an owner-only page.

A proxy in front of the gateway passes a page on only when this answers 2xx,
so the probe must refuse every role below owner, and a missing session must
stay the gateway's own 401.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.authz import Role
from src.api.middleware.auth import AuthMiddleware
from src.api.routers.auth_routes import router as auth_router
from src.cli.auth.usermgr import UserManager
from src.infrastructure.auth.session_store import SessionStore
from src.infrastructure.auth.users_file_auth import users_file_auth
from src.infrastructure.config import reset_settings
from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

pytestmark = pytest.mark.unit

PATH = "/api/v1/auth/check/owner"


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[FastAPI]:
    monkeypatch.setenv("DEV_DISABLE_AUTH", "false")
    reset_settings()
    users = UserManager(tmp_path / "users.json")
    for role in Role:
        users.add_user(role.value, "pw", role)
    gateway = FastAPI()
    register_domain_exception_handlers(gateway)
    gateway.add_middleware(AuthMiddleware)
    gateway.state.session_store = SessionStore()
    gateway.state.auth_manager = users_file_auth(tmp_path / "users.json")
    gateway.include_router(auth_router)
    yield gateway
    reset_settings()


def _cookie(app: FastAPI, role: Role) -> dict[str, str]:
    user = app.state.auth_manager.verify_credentials(role.value, "pw")
    return {"Cookie": f"session={app.state.session_store.create_session(user)}"}


def test_an_owner_passes(app: FastAPI) -> None:
    resp = TestClient(app).get(PATH, headers=_cookie(app, Role.OWNER))
    assert resp.status_code == 200
    assert resp.json()["data"] == {"role": "owner", "requiredRole": "owner"}


@pytest.mark.parametrize("role", [Role.VIEWER, Role.OPERATOR])
def test_every_role_below_owner_is_refused(app: FastAPI, role: Role) -> None:
    assert TestClient(app).get(PATH, headers=_cookie(app, role)).status_code == 403


def test_no_session_is_the_gateways_own_401(app: FastAPI) -> None:
    resp = TestClient(app).get(PATH)
    assert resp.status_code == 401
    assert resp.headers["content-type"].startswith("application/")


def test_an_owner_demoted_is_refused_from_the_next_request(app: FastAPI, tmp_path: Path) -> None:
    headers = _cookie(app, Role.OWNER)
    users = UserManager(tmp_path / "users.json")
    users.add_user("another-owner", "pw", Role.OWNER)  # the last owner may not be demoted
    users.set_role("owner", Role.OPERATOR)
    assert TestClient(app).get(PATH, headers=headers).status_code == 403
