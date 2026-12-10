# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The setup routes over HTTP: status, a claim that signs the first owner in, and each refusal.

A refused claim is a problem response whose type a console branches on, with
the gateway's own words as its detail, never a bare 500.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.middleware.auth import AuthMiddleware
from src.api.routers.auth_routes import router as auth_router
from src.api.routers.setup_routes import router as setup_router
from src.core.auth.first_owner import CodePurpose, display_code
from src.core.auth.one_time_codes import MAX_WRONG_CODES
from src.infrastructure.auth.session_store import SessionStore
from src.infrastructure.auth.setup_code_store import SetupCodeStore, setup_code_path
from src.infrastructure.auth.users_file_auth import users_file_auth
from src.infrastructure.config import reset_settings
from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    import httpx

pytestmark = pytest.mark.unit

PASSWORD = "a-long-password"  # noqa: S105 — test-only credential
WRONG = "2222-2222-2222"


@pytest.fixture
def users_file(tmp_path: Path) -> Path:
    return tmp_path / "users.json"


@pytest.fixture
def client(users_file: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DEV_DISABLE_AUTH", "false")
    reset_settings()
    gateway = FastAPI()
    register_domain_exception_handlers(gateway)
    gateway.add_middleware(AuthMiddleware)
    gateway.state.session_store = SessionStore()
    gateway.state.auth_manager = users_file_auth(users_file)
    gateway.include_router(auth_router)
    gateway.include_router(setup_router)
    with TestClient(gateway) as test_client:
        yield test_client
    reset_settings()


def _code(users_file: Path) -> str:
    return display_code(SetupCodeStore(setup_code_path(users_file)).issue(CodePurpose.FIRST_OWNER))


def _claim(client: TestClient, code: str, username: str = "alice") -> httpx.Response:
    return client.post("/api/v1/setup/claim", json={"code": code, "username": username, "password": PASSWORD})


def test_an_unclaimed_gateway_says_so_and_the_code_signs_its_first_owner_in(
    client: TestClient, users_file: Path
) -> None:
    status = client.get("/api/v1/setup/status").json()["data"]
    assert status == {"claimed": False, "recoveryPending": False}

    resp = _claim(client, _code(users_file))
    assert resp.status_code == 200
    assert resp.json()["data"]["user"]["role"] == "owner"
    assert client.get("/api/v1/auth/me").json()["data"]["username"] == "alice"
    assert client.get("/api/v1/setup/status").json()["data"]["claimed"] is True


@pytest.mark.parametrize(
    ("given", "status", "problem"),
    [
        ("wrong", 401, "urn:problem-type:setup-wrong-code"),
        ("claimed", 409, "urn:problem-type:setup-already-claimed"),
        ("bad owner", 422, "urn:problem-type:setup-invalid-owner"),
    ],
)
def test_a_refused_claim_is_a_problem_with_the_gateways_words(
    client: TestClient, users_file: Path, given: str, status: int, problem: str
) -> None:
    code = _code(users_file)
    if given == "claimed":
        assert _claim(client, code).status_code == 200
    resp = _claim(client, WRONG if given == "wrong" else code, "-bad" if given == "bad owner" else "bob")
    assert resp.status_code == status
    body = resp.json()
    assert body["type"] == problem
    assert body["title"] == "Setup refused"
    assert body["detail"]


def test_a_claimed_gateway_names_no_command_from_inside_its_container(client: TestClient, users_file: Path) -> None:
    """The 409 reaches a client of the API, never a shell in the gateway-server container.

    ``gw-setup-code`` runs only inside that container, so a detail that names it sends the
    reader to a command their own shell does not have.
    """
    code = _code(users_file)
    assert _claim(client, code).status_code == 200

    resp = _claim(client, code, "bob")

    assert resp.status_code == 409
    assert "gw-setup-code" not in resp.json()["detail"]


def test_too_many_wrong_codes_is_a_429_even_for_the_right_one(client: TestClient, users_file: Path) -> None:
    code = _code(users_file)
    for _ in range(MAX_WRONG_CODES):
        assert _claim(client, WRONG).status_code == 401
    resp = _claim(client, code)
    assert resp.status_code == 429
    assert resp.json()["type"] == "urn:problem-type:setup-too-many-codes"


def test_a_damaged_users_file_answers_503_and_never_offers_a_claim(client: TestClient, users_file: Path) -> None:
    """With no good copy of the users the gateway refuses, never reads as unclaimed, and names no host path."""
    code = _code(users_file)
    users_file.write_text("{ half a file")
    for response in (client.get("/api/v1/setup/status"), _claim(client, code, "mallory")):
        assert response.status_code == 503, response.text
        body = response.json()
        assert body["type"] == "urn:problem-type:users-file-unreadable"
        assert str(users_file) not in response.text
        assert "half a file" not in response.text
    assert users_file.read_text() == "{ half a file"
    assert SetupCodeStore(setup_code_path(users_file)).purpose() is CodePurpose.FIRST_OWNER
