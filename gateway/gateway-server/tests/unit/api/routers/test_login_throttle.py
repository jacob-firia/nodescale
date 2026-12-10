# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Password guessing at the login route: limited per address, and never stalls the gateway.

An address that sends five wrong passwords inside the minute
gets 429, with Retry-After, until the window passes, even with the right
password; another address signs in meanwhile. The hash is checked in a worker
thread, so the event loop keeps serving while it runs. An unknown username
costs one hash check, as a wrong password does, so its answer time does not
say which names exist.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pytest

from src.core.auth.one_time_codes import MAX_WRONG_CODES, WRONG_CODE_WINDOW_S
from src.core.shared.clock import TestClock, reset_clock, set_clock
from src.infrastructure.auth.auth_rules import pwd_context
from src.infrastructure.config import reset_settings
from tests.unit.api.routers._people import PASSWORDS, browser, people_app, problem, write_people

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    import httpx
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit


@pytest.fixture
def clock() -> Iterator[TestClock]:
    test_clock = TestClock(start=datetime(2026, 11, 20, 9, 0, tzinfo=UTC).timestamp())
    set_clock(test_clock)
    yield test_clock
    reset_clock()


@pytest.fixture
def gateway(tmp_path: Path, clock: TestClock) -> Iterator[FastAPI]:
    users_file = tmp_path / "users.json"
    write_people(users_file)
    yield people_app(users_file)
    reset_settings()


def login(client: TestClient, username: str, password: str, peer: str = "10.0.0.5") -> httpx.Response:
    return client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}, headers={"x-test-peer": peer}
    )


def test_an_address_past_the_limit_gets_429_until_the_window_passes(gateway: FastAPI, clock: TestClock) -> None:
    client = browser(gateway)
    for _ in range(MAX_WRONG_CODES):
        assert login(client, "alex.morgan", "wrong").status_code == 401

    blocked = login(client, "alex.morgan", PASSWORDS["alex.morgan"])
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == str(int(WRONG_CODE_WINDOW_S))
    assert problem(blocked)[0] == 429

    clock.advance(WRONG_CODE_WINDOW_S + 1)
    assert login(client, "alex.morgan", PASSWORDS["alex.morgan"]).status_code == 200


def test_the_limit_is_per_address(gateway: FastAPI) -> None:
    client = browser(gateway)
    for _ in range(MAX_WRONG_CODES):
        login(client, "alex.morgan", "wrong", peer="10.0.0.5")
    assert login(client, "alex.morgan", "wrong", peer="10.0.0.5").status_code == 429
    assert login(browser(gateway), "alex.morgan", PASSWORDS["alex.morgan"], peer="10.0.0.6").status_code == 200


def test_unknown_names_count_toward_the_limit(gateway: FastAPI) -> None:
    client = browser(gateway)
    for i in range(MAX_WRONG_CODES):
        assert login(client, f"nobody-{i}", "wrong").status_code == 401
    assert login(client, "alex.morgan", PASSWORDS["alex.morgan"]).status_code == 429


def test_a_right_password_does_not_count(gateway: FastAPI) -> None:
    client = browser(gateway)
    for _ in range(MAX_WRONG_CODES + 2):
        assert login(client, "alex.morgan", PASSWORDS["alex.morgan"]).status_code == 200


def _counting(real: Callable[..., bool], calls: list[Any]) -> Callable[..., bool]:
    """*real*, recording each call's arguments in *calls*."""

    def verify(*args: Any, **kwargs: Any) -> bool:
        calls.append(args)
        return real(*args, **kwargs)

    return verify


def test_a_blocked_address_is_not_hashed(gateway: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    client = browser(gateway)
    for _ in range(MAX_WRONG_CODES):
        login(client, "alex.morgan", "wrong")
    calls: list[Any] = []
    real = pwd_context.verify
    monkeypatch.setattr(pwd_context, "verify", _counting(real, calls))
    assert login(client, "alex.morgan", "wrong").status_code == 429
    assert calls == []


def test_the_hash_is_checked_off_the_event_loop(gateway: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    loops: list[bool] = []
    real = pwd_context.verify

    def verify(*args: Any, **kwargs: Any) -> bool:
        try:
            asyncio.get_running_loop()
            loops.append(True)
        except RuntimeError:
            loops.append(False)
        return real(*args, **kwargs)

    monkeypatch.setattr(pwd_context, "verify", verify)
    assert login(browser(gateway), "alex.morgan", PASSWORDS["alex.morgan"]).status_code == 200
    assert loops == [False]


@pytest.mark.parametrize("username", ["alex.morgan", "nobody"])
def test_an_unknown_name_costs_one_hash_check_like_a_wrong_password(
    gateway: FastAPI, monkeypatch: pytest.MonkeyPatch, username: str
) -> None:
    calls: list[Any] = []
    real = pwd_context.verify
    monkeypatch.setattr(pwd_context, "verify", _counting(real, calls))
    assert login(browser(gateway), username, "wrong").status_code == 401
    assert len(calls) == 1
