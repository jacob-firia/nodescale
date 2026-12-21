# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The setup claim, the welcome code, a password change, the Users page and agent keys run off the event loop.

Each waits for the users file's lock, and a code or a password also costs Argon2 work; both run
in a worker thread, while every other request goes on being served. Each test holds every wait
for the lock or every Argon2 call in its thread until the event loop has run (``Held``), and
checks that each ran off the loop and saw the loop run meanwhile. The wrong-code limits still
count on the loop: the setup claim and welcome route tests cover them.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Any

import httpx
import pytest

from src.core.auth.first_owner import CodePurpose, display_code
from src.infrastructure.auth import auth_rules
from src.infrastructure.auth.auth_rules import pwd_context
from src.infrastructure.auth.setup_code_store import SetupCodeStore, setup_code_path
from src.infrastructure.config import reset_settings
from tests._off_loop import Held
from tests.unit.api.routers._people import KEY, PASSWORDS, people_app, write_people

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator
    from pathlib import Path

    from fastapi import FastAPI

pytestmark = pytest.mark.unit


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


@contextlib.asynccontextmanager
async def _browser(gateway: FastAPI, username: str | None = None) -> AsyncIterator[httpx.AsyncClient]:
    """A browser on the test's own event loop, so the loop a held call waits for is the one serving it."""
    transport = httpx.ASGITransport(app=gateway)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        if username is not None:
            resp = await client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORDS[username]})
            assert resp.status_code == 200, resp.text
        yield client


def _hold_the_lock(monkeypatch: pytest.MonkeyPatch) -> Held[Any]:
    """Each wait for the users file's lock first waits, in the thread that takes it, for the loop to run."""
    lock = Held(auth_rules.users_file_lock)
    monkeypatch.setattr(auth_rules, "users_file_lock", lock)
    return lock


def _hold_argon2(monkeypatch: pytest.MonkeyPatch) -> list[Held[Any]]:
    held = [Held(pwd_context.hash), Held(pwd_context.verify)]
    monkeypatch.setattr(pwd_context, "hash", held[0])
    monkeypatch.setattr(pwd_context, "verify", held[1])
    return held


async def _version(owner: httpx.AsyncClient, username: str) -> str:
    rows = (await owner.get("/api/v1/users")).json()["data"]["users"]
    return str(next(row for row in rows if row["username"] == username)["version"])


def _recovery_code(users_file: Path) -> str:
    """A recovery code for the gateway, as ``gw-setup-code new`` prints it once it has an owner."""
    return display_code(SetupCodeStore(setup_code_path(users_file)).issue(CodePurpose.RECOVERY))


async def _claim(client: httpx.AsyncClient, code: str) -> httpx.Response:
    return await client.post(
        "/api/v1/setup/claim",
        json={"code": code, "username": "riley.park", "password": "riley-owner-password"},
        headers={"x-test-peer": "10.0.0.5"},
    )


@pytest.mark.usefixtures("gateway")
async def test_a_setup_claim_checks_the_code_and_hashes_the_password_off_the_loop(
    users_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = _recovery_code(users_file)
    hash_, verify = _hold_argon2(monkeypatch)
    # Made after Argon2 is held: the setup claim takes its hash function when the gateway is made.
    async with _browser(people_app(users_file)) as riley:
        resp = await _claim(riley, code)
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["recovered"] is True
    assert hash_.on_loop == [False]
    assert verify.on_loop == [False, False]  # the code, then the new owner's sign-in
    assert hash_.loop_ran == [True]
    assert verify.loop_ran == [True, True]


async def test_a_wrong_setup_code_is_checked_off_the_loop(
    gateway: FastAPI, users_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _recovery_code(users_file)
    _, verify = _hold_argon2(monkeypatch)
    async with _browser(gateway) as stranger:
        resp = await _claim(stranger, "2222-2222-2222")
    assert resp.status_code == 401
    assert verify.on_loop == [False]
    assert verify.loop_ran == [True]


async def test_a_setup_claim_waits_for_the_lock_off_the_loop(
    gateway: FastAPI, users_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = _recovery_code(users_file)
    async with _browser(gateway) as riley:
        lock = _hold_the_lock(monkeypatch)
        resp = await _claim(riley, code)
    assert resp.status_code == 200, resp.text
    assert lock.on_loop == [False]
    assert lock.loop_ran == [True]


async def test_a_welcome_checks_the_code_and_hashes_the_password_off_the_loop(
    gateway: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _browser(gateway, "alex.morgan") as alex:
        resp = await alex.post("/api/v1/users", json={"username": "priya.shah", "displayName": "P", "role": "viewer"})
        code = resp.json()["data"]["code"]
    hash_, verify = _hold_argon2(monkeypatch)
    async with _browser(gateway) as priya:
        resp = await priya.post(
            "/api/v1/auth/welcome",
            json={"code": code, "password": "priya-password-1", "confirm": "priya-password-1"},
            headers={"x-test-peer": "10.0.0.5"},
        )
    assert resp.status_code == 200, resp.text
    assert hash_.on_loop == [False]
    assert verify.on_loop == [False]
    assert hash_.loop_ran == [True]
    assert verify.loop_ran == [True]


async def test_a_wrong_welcome_code_is_checked_off_the_loop(gateway: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    async with _browser(gateway, "alex.morgan") as alex:
        await alex.post("/api/v1/users", json={"username": "priya.shah", "displayName": "P", "role": "viewer"})
    _, verify = _hold_argon2(monkeypatch)
    async with _browser(gateway) as stranger:
        resp = await stranger.post(
            "/api/v1/auth/welcome",
            json={"code": "AAAA-BBBB-CCCC", "password": "guess-password-1", "confirm": "guess-password-1"},
            headers={"x-test-peer": "10.0.0.9"},
        )
    assert resp.status_code == 401
    assert verify.on_loop == [False]
    assert verify.loop_ran == [True]


async def test_a_password_change_checks_and_hashes_off_the_loop(
    gateway: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _browser(gateway, "riley.park") as riley:
        hash_, verify = _hold_argon2(monkeypatch)
        resp = await riley.post(
            "/api/v1/me/password",
            json={"currentPassword": PASSWORDS["riley.park"], "newPassword": "a-new-password-1"},
        )
    assert resp.status_code == 200, resp.text
    assert verify.on_loop == [False]
    assert hash_.on_loop == [False]
    assert verify.loop_ran == [True]
    assert hash_.loop_ran == [True]


async def _add(owner: httpx.AsyncClient) -> httpx.Response:
    return await owner.post("/api/v1/users", json={"username": "sam.lee", "displayName": "Sam", "role": "viewer"})


async def _change(owner: httpx.AsyncClient) -> httpx.Response:
    version = await _version(owner, "riley.park")
    return await owner.patch(f"/api/v1/users/riley.park?version={version}", json={"role": "operator"})


async def _reset(owner: httpx.AsyncClient) -> httpx.Response:
    version = await _version(owner, "riley.park")
    return await owner.post(f"/api/v1/users/riley.park/reset?version={version}")


async def _remove(owner: httpx.AsyncClient) -> httpx.Response:
    version = await _version(owner, "riley.park")
    return await owner.delete(f"/api/v1/users/riley.park?version={version}")


async def _turn_off_a_key(owner: httpx.AsyncClient) -> httpx.Response:
    return await owner.delete("/api/v1/users/jamie.chen/agent-key")


async def _turn_off_my_key(jamie: httpx.AsyncClient) -> httpx.Response:
    return await jamie.delete(f"/api/v1/me/agent-key?jti={KEY['jti']}")


@pytest.mark.parametrize(
    ("who", "write"),
    [
        ("alex.morgan", _add),
        ("alex.morgan", _change),
        ("alex.morgan", _reset),
        ("alex.morgan", _remove),
        ("alex.morgan", _turn_off_a_key),
        ("jamie.chen", _turn_off_my_key),
    ],
    ids=["add", "change", "reset", "remove", "turn-off-a-key", "turn-off-my-key"],
)
async def test_a_users_file_write_waits_for_the_lock_off_the_loop(
    gateway: FastAPI, monkeypatch: pytest.MonkeyPatch, who: str, write: Any
) -> None:
    async with _browser(gateway, who) as client:
        lock = _hold_the_lock(monkeypatch)
        resp = await write(client)
    assert resp.status_code in (200, 201), resp.text
    assert lock.on_loop == [False]
    assert lock.loop_ran == [True]
