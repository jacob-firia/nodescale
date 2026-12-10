# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A password session holds the role the users file gives its user now, not the one it signed in with.

Removing a user ends their sessions at their next request, and a role change
counts from the next request, without a restart. A cloud-signed session has
no local record and keeps the role its token granted.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from src.api.authz import Role, min_role, require_role
from src.api.middleware.auth import AuthMiddleware
from src.cli.auth.usermgr import UserManager
from src.infrastructure.auth.session_store import SessionStore
from src.infrastructure.auth.users_file_auth import users_file_auth
from src.infrastructure.config import reset_settings
from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

pytestmark = pytest.mark.unit

VIEWER = Depends(require_role(Role.VIEWER))


@pytest.fixture
def gateway(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[FastAPI, UserManager]]:
    monkeypatch.setenv("DEV_DISABLE_AUTH", "false")
    reset_settings()
    users = UserManager(tmp_path / "users.json")
    users.add_user("dana", "pw", Role.OPERATOR)
    app = FastAPI()
    register_domain_exception_handlers(app)
    app.add_middleware(AuthMiddleware)
    app.state.session_store = SessionStore()
    app.state.auth_manager = users_file_auth(tmp_path / "users.json")

    @app.get("/api/v1/me")
    async def me(user: dict[str, Any] = VIEWER) -> dict[str, Any]:
        return {"role": user["role"]}

    @app.post("/api/v1/write", dependencies=[min_role(Role.OPERATOR)])
    async def write() -> dict[str, str]:
        return {"ok": "yes"}

    _ = (me, write)
    yield app, users
    reset_settings()


def _sign_in(app: FastAPI, username: str, password: str) -> dict[str, str]:
    user = app.state.auth_manager.verify_credentials(username, password)
    return {"Cookie": f"session={app.state.session_store.create_session(user)}"}


def test_a_demotion_counts_from_the_next_request(gateway: tuple[FastAPI, UserManager]) -> None:
    app, users = gateway
    client = TestClient(app)
    headers = _sign_in(app, "dana", "pw")
    assert client.post("/api/v1/write", headers=headers).status_code == 200

    users.set_role("dana", Role.VIEWER)
    assert client.post("/api/v1/write", headers=headers).status_code == 403
    assert client.get("/api/v1/me", headers=headers).json() == {"role": "viewer"}

    users.set_role("dana", Role.OWNER)
    assert client.post("/api/v1/write", headers=headers).status_code == 200


def test_removing_a_user_ends_their_session(gateway: tuple[FastAPI, UserManager]) -> None:
    app, users = gateway
    client = TestClient(app)
    headers = _sign_in(app, "dana", "pw")
    session_id = headers["Cookie"].removeprefix("session=")
    assert client.get("/api/v1/me", headers=headers).status_code == 200

    users.delete_user("dana")
    response = client.get("/api/v1/me", headers=headers)
    assert response.status_code == 401
    assert app.state.session_store.get_session(session_id) is None

    # Adding the name back does not revive the ended session.
    users.add_user("dana", "pw", Role.OWNER)
    assert client.get("/api/v1/me", headers=headers).status_code == 401


def test_a_cloud_signed_session_keeps_its_granted_role(gateway: tuple[FastAPI, UserManager]) -> None:
    """It has no record in the users file, so it is never looked up there."""
    app, _ = gateway
    client = TestClient(app)
    session_id = app.state.session_store.create_session(
        {"username": "ops@example.com", "role": "operator", "auth_source": "cloud-assert"}
    )
    headers = {"Cookie": f"session={session_id}"}
    assert client.post("/api/v1/write", headers=headers).status_code == 200
    assert client.get("/api/v1/me", headers=headers).json() == {"role": "operator"}


def test_a_request_reads_the_users_file_only_when_it_changed(gateway: tuple[FastAPI, UserManager]) -> None:
    from unittest.mock import patch

    app, _ = gateway
    client = TestClient(app)
    headers = _sign_in(app, "dana", "pw")
    client.get("/api/v1/me", headers=headers)
    with patch("src.infrastructure.auth.file_user_repository.load_users_from_file") as reread:
        for _ in range(5):
            assert client.get("/api/v1/me", headers=headers).status_code == 200
    reread.assert_not_called()


def test_a_users_file_with_no_good_copy_answers_503_and_keeps_the_session(
    gateway: tuple[FastAPI, UserManager], tmp_path: Path
) -> None:
    """A damaged file read before any good copy is held refuses the request; it neither passes nor signs out."""
    app, _ = gateway
    client = TestClient(app)
    headers = _sign_in(app, "dana", "pw")
    users_file = tmp_path / "users.json"
    good = users_file.read_bytes()
    app.state.auth_manager = users_file_auth(users_file)  # a fresh reader, as after a restart
    users_file.write_text("{ half a file")
    for request in (client.get("/api/v1/me", headers=headers), client.post("/api/v1/write", headers=headers)):
        assert request.status_code == 503, request.text
        assert str(users_file) not in request.text
    users_file.write_bytes(good)
    assert client.get("/api/v1/me", headers=headers).json() == {"role": "operator"}
