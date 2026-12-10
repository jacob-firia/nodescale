# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Changing your own password: it asks for the current one, keeps this browser and signs out the others."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from src.core.auth.agent_tokens import AUTH_SOURCE_CLOUD_AGENT
from src.infrastructure.config import reset_settings
from tests.unit.api.routers._people import PASSWORDS, browser, people_app, problem, users_on_disk, write_people

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from fastapi import FastAPI

pytestmark = pytest.mark.unit

ROUTE = "/api/v1/me/password"


@pytest.fixture
def users_file(tmp_path: Path) -> Path:
    path = tmp_path / "users.json"
    write_people(path)
    return path


@pytest.fixture
def gateway(users_file: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[FastAPI]:
    monkeypatch.setenv("DEV_DISABLE_AUTH", "false")
    reset_settings()
    yield people_app(users_file)
    reset_settings()


def _login(gateway: FastAPI, username: str, password: str) -> int:
    return browser(gateway).post("/api/v1/auth/login", json={"username": username, "password": password}).status_code


@pytest.mark.parametrize("who", ["riley.park", "jamie.chen", "alex.morgan"])
def test_every_role_changes_their_own_password_keeping_this_browser_and_ending_the_others(
    gateway: FastAPI, who: str
) -> None:
    this, other = browser(gateway, who), browser(gateway, who)
    bystander = browser(gateway, "alex.morgan" if who != "alex.morgan" else "jamie.chen")
    resp = this.post(ROUTE, json={"currentPassword": PASSWORDS[who], "newPassword": "a-new-password-1"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"] == {"otherSessionsEnded": 1}
    assert this.get("/api/v1/auth/me").status_code == 200
    assert other.get("/api/v1/auth/me").status_code == 401
    assert bystander.get("/api/v1/auth/me").status_code == 200
    assert _login(gateway, who, PASSWORDS[who]) == 401
    assert _login(gateway, who, "a-new-password-1") == 200


def test_a_wrong_current_password_changes_nothing(gateway: FastAPI, users_file: Path) -> None:
    this, other = browser(gateway, "riley.park"), browser(gateway, "riley.park")
    before = users_file.read_bytes()
    resp = this.post(ROUTE, json={"currentPassword": "not-it-at-all", "newPassword": "a-new-password-1"})
    assert problem(resp) == (400, "Wrong current password", "That is not your current password.")
    assert users_file.read_bytes() == before
    assert other.get("/api/v1/auth/me").status_code == 200
    assert _login(gateway, "riley.park", PASSWORDS["riley.park"]) == 200


def test_a_short_new_password_changes_nothing(gateway: FastAPI, users_file: Path) -> None:
    before = users_file.read_bytes()
    resp = browser(gateway, "riley.park").post(
        ROUTE, json={"currentPassword": PASSWORDS["riley.park"], "newPassword": "short"}
    )
    assert resp.status_code == 400
    assert users_file.read_bytes() == before


def test_no_one_signed_in_cannot_change_a_password(gateway: FastAPI, users_file: Path) -> None:
    before = users_file.read_bytes()
    resp = browser(gateway).post(ROUTE, json={"currentPassword": "x", "newPassword": "a-new-password-1"})
    assert resp.status_code == 401
    assert users_file.read_bytes() == before


def test_an_agent_session_cannot_change_its_persons_password(gateway: FastAPI, users_file: Path) -> None:
    """An agent session holds no password; knowing its person's password still gives it no say over it."""
    session = gateway.state.session_store.create_session(
        {"username": "jamie.chen", "role": "operator", "is_admin": False, "auth_source": AUTH_SOURCE_CLOUD_AGENT}
    )
    agent = browser(gateway)
    agent.cookies.set("session", session)
    before = users_file.read_bytes()
    resp = agent.post(ROUTE, json={"currentPassword": PASSWORDS["jamie.chen"], "newPassword": "a-new-password-1"})
    assert problem(resp) == (403, "Sign in with your password", "Sign in with your password to change it.")
    assert users_file.read_bytes() == before
    assert "agent_keys" in users_on_disk(users_file)["jamie.chen"]
