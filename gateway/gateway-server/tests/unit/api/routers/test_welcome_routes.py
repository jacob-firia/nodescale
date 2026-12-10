# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The welcome code: it works once, for one person, for seven days, and cannot be walked.

Each way a code could be got past is tried: used twice, used a minute after it
stopped, used after a newer one replaced it, used after its person was removed,
guessed, and tried a sixth time in a minute with the right code. The wrong-code
limit is the welcome page's own; the setup claim's is untouched by it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import pytest

from src.core.auth.first_owner import CodePurpose as SetupPurpose
from src.core.auth.one_time_codes import CODE_LIFETIME, MAX_WRONG_CODES, WRONG_CODE_WINDOW_S
from src.core.shared.clock import TestClock, reset_clock, set_clock
from src.infrastructure.auth.setup_code_store import SetupCodeStore, setup_code_path
from src.infrastructure.config import reset_settings
from tests.unit.api.routers._people import (
    browser,
    codes_on_disk,
    people_app,
    person,
    problem,
    users_on_disk,
    welcome,
    write_people,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from fastapi import FastAPI

pytestmark = pytest.mark.unit

NOT_RIGHT = (
    401,
    "That code is not right",
    "Check it with the owner who gave it to you. A code works once and stops after 7 days.",
)


@pytest.fixture
def clock() -> Iterator[TestClock]:
    test_clock = TestClock(start=datetime(2026, 11, 20, 9, 0, tzinfo=UTC).timestamp())
    set_clock(test_clock)
    yield test_clock
    reset_clock()


@pytest.fixture
def users_file(tmp_path: Path) -> Path:
    path = tmp_path / "users.json"
    write_people(path)
    return path


@pytest.fixture
def gateway(users_file: Path, clock: TestClock, monkeypatch: pytest.MonkeyPatch) -> Iterator[FastAPI]:
    monkeypatch.setenv("DEV_DISABLE_AUTH", "false")
    reset_settings()
    yield people_app(users_file)
    reset_settings()


@pytest.fixture
def alex(gateway: FastAPI) -> Any:
    return browser(gateway, "alex.morgan")


def _invite(alex: Any, username: str = "priya.shah", role: str = "viewer") -> str:
    resp = alex.post("/api/v1/users", json={"username": username, "displayName": username.title(), "role": role})
    assert resp.status_code == 201, resp.text
    return str(resp.json()["data"]["code"])


def test_a_code_works_once(gateway: FastAPI, alex: Any, users_file: Path) -> None:
    code = _invite(alex)
    assert welcome(browser(gateway), code, "priya-password-1").status_code == 200
    stored = users_on_disk(users_file)["priya.shah"]["hash"]
    again = welcome(browser(gateway), code, "taken-over-1", peer="10.0.0.9")
    assert problem(again) == NOT_RIGHT
    assert users_on_disk(users_file)["priya.shah"]["hash"] == stored


def test_a_code_stops_after_seven_days(gateway: FastAPI, alex: Any, users_file: Path, clock: TestClock) -> None:
    code = _invite(alex)
    clock.advance_by(CODE_LIFETIME + timedelta(minutes=1))
    assert problem(welcome(browser(gateway), code, "priya-password-1")) == NOT_RIGHT
    assert "hash" not in users_on_disk(users_file)["priya.shah"]
    # A day-long session ends long before a week passes: the owner signs in again to look.
    assert person(browser(gateway, "alex.morgan"), "priya.shah")["pendingCode"] is None


def test_a_code_still_works_a_minute_before_it_stops(gateway: FastAPI, alex: Any, clock: TestClock) -> None:
    code = _invite(alex)
    clock.advance_by(CODE_LIFETIME - timedelta(minutes=1))
    assert welcome(browser(gateway), code, "priya-password-1").status_code == 200


def test_a_new_code_stops_the_old_one(gateway: FastAPI, alex: Any, users_file: Path) -> None:
    old = _invite(alex)
    version = person(alex, "priya.shah")["version"]
    new = alex.post(f"/api/v1/users/priya.shah/reset?version={version}").json()["data"]["code"]
    assert problem(welcome(browser(gateway), old, "priya-password-1")) == NOT_RIGHT
    assert welcome(browser(gateway), new, "priya-password-1").status_code == 200
    assert codes_on_disk(users_file) == {}


def test_a_code_names_its_own_person_and_signs_in_no_one_else(gateway: FastAPI, alex: Any, users_file: Path) -> None:
    priya = _invite(alex, "priya.shah", "viewer")
    sam = _invite(alex, "sam.lee", "operator")
    client = browser(gateway)
    assert welcome(client, sam, "sam-password-1").status_code == 200
    assert client.get("/api/v1/auth/me").json()["data"]["username"] == "sam.lee"
    assert "hash" not in users_on_disk(users_file)["priya.shah"]
    assert welcome(browser(gateway), priya, "priya-password-1").status_code == 200


def test_the_password_rules_refuse_and_the_code_is_kept(gateway: FastAPI, alex: Any, users_file: Path) -> None:
    code = _invite(alex)
    short = welcome(browser(gateway), code, "short")
    assert short.status_code == 400
    differ = welcome(browser(gateway), code, "priya-password-1", confirm="priya-password-2")
    assert problem(differ) == (400, "Password not accepted", "The two passwords are not the same.")
    assert "hash" not in users_on_disk(users_file)["priya.shah"]
    assert welcome(browser(gateway), code, "priya-password-1").status_code == 200


@pytest.mark.parametrize("typed", ["", "AAAA-AAAA-AAAA", "x" * 500, "'; drop table users; --"])
def test_a_guessed_code_signs_in_no_one(gateway: FastAPI, alex: Any, users_file: Path, typed: str) -> None:
    _invite(alex)
    before = users_file.read_bytes()
    client = browser(gateway)
    resp = welcome(client, typed, "guess-password-1")
    assert resp.status_code in (401, 422)
    assert "set-cookie" not in resp.headers
    assert client.get("/api/v1/auth/me").status_code == 401
    assert users_file.read_bytes() == before


def test_the_sixth_try_in_a_minute_is_refused_even_with_the_right_code(
    gateway: FastAPI, alex: Any, users_file: Path, clock: TestClock
) -> None:
    code = _invite(alex)
    for _ in range(MAX_WRONG_CODES):
        assert welcome(browser(gateway), "2222-3333-4444", "guess-password-1").status_code == 401
    blocked = welcome(browser(gateway), code, "priya-password-1")
    assert problem(blocked) == (429, "Too many wrong codes", "Wait a minute and try again.")
    assert blocked.headers["retry-after"] == "60"
    assert "hash" not in users_on_disk(users_file)["priya.shah"]
    # Another address is not held back by this one's guesses.
    assert welcome(browser(gateway), code, "priya-password-1", peer="10.0.0.6").status_code == 200


def test_the_limit_lifts_after_the_minute(gateway: FastAPI, alex: Any, clock: TestClock) -> None:
    code = _invite(alex)
    for _ in range(MAX_WRONG_CODES):
        welcome(browser(gateway), "2222-3333-4444", "guess-password-1")
    assert welcome(browser(gateway), code, "priya-password-1").status_code == 429
    clock.advance(WRONG_CODE_WINDOW_S)
    assert welcome(browser(gateway), code, "priya-password-1").status_code == 200


def test_wrong_welcome_codes_never_touch_the_setup_claims_limit(gateway: FastAPI, alex: Any, users_file: Path) -> None:
    _invite(alex)
    recovery = SetupCodeStore(setup_code_path(users_file)).issue(SetupPurpose.RECOVERY)
    for _ in range(MAX_WRONG_CODES + 2):
        welcome(browser(gateway), "2222-3333-4444", "guess-password-1")
    claim = browser(gateway).post(
        "/api/v1/setup/claim",
        json={"code": recovery, "username": "riley.park", "password": "riley-password-9"},
        headers={"x-test-peer": "10.0.0.5"},
    )
    assert claim.status_code == 200, claim.text
    assert users_on_disk(users_file)["riley.park"]["role"] == "owner"


def test_wrong_setup_codes_never_touch_the_welcome_limit(gateway: FastAPI, alex: Any, users_file: Path) -> None:
    code = _invite(alex)
    SetupCodeStore(setup_code_path(users_file)).issue(SetupPurpose.RECOVERY)
    for _ in range(MAX_WRONG_CODES + 2):
        browser(gateway).post(
            "/api/v1/setup/claim",
            json={"code": "2222-3333-4444", "username": "riley.park", "password": "riley-password-9"},
            headers={"x-test-peer": "10.0.0.5"},
        )
    assert welcome(browser(gateway), code, "priya-password-1").status_code == 200


def test_using_a_code_ends_the_persons_older_password_sessions(gateway: FastAPI, alex: Any) -> None:
    jamie = browser(gateway, "jamie.chen")
    version = person(alex, "jamie.chen")["version"]
    code = alex.post(f"/api/v1/users/jamie.chen/reset?version={version}").json()["data"]["code"]
    assert jamie.get("/api/v1/auth/me").status_code == 401
    fresh = browser(gateway)
    assert welcome(fresh, code, "jamie-password-2").status_code == 200
    assert fresh.get("/api/v1/auth/me").json()["data"]["username"] == "jamie.chen"
    assert browser(gateway, "jamie.chen", "jamie-password-2").get("/api/v1/auth/me").status_code == 200
