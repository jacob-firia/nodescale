# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The Users page's routes: only an owner reaches them, and each refusal holds when tried.

Every write is tried the way it could go wrong: by a viewer and an operator, by
the only owner on themselves, on a record another owner changed since the list
was read, and on the owner's own password. A refused write leaves the users
file as it was, byte for byte.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from src.infrastructure.config import reset_settings
from tests.unit.api.routers._people import (
    KEY,
    PASSWORDS,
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

ONLY_OWNER = ("Alex Morgan is the only owner", "Make someone else an owner first, so this gateway always has one.")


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


@pytest.fixture
def alex(gateway: FastAPI) -> Any:
    return browser(gateway, "alex.morgan")


OWNER_ROUTES = [
    ("GET", "/api/v1/users", None),
    ("POST", "/api/v1/users", {"username": "priya.shah", "displayName": "Priya Shah", "role": "owner"}),
    ("PATCH", "/api/v1/users/alex.morgan?version=x", {"role": "viewer"}),
    ("DELETE", "/api/v1/users/alex.morgan?version=x", None),
    ("POST", "/api/v1/users/alex.morgan/reset?version=x", None),
]


@pytest.mark.parametrize("who", ["jamie.chen", "riley.park"])
@pytest.mark.parametrize(("method", "path", "body"), OWNER_ROUTES)
def test_an_operator_or_viewer_is_refused_every_users_route_and_nothing_changes(
    gateway: FastAPI, users_file: Path, who: str, method: str, path: str, body: dict[str, Any] | None
) -> None:
    before = users_file.read_bytes()
    resp = browser(gateway, who).request(method, path, json=body)
    assert resp.status_code == 403, resp.text
    assert users_file.read_bytes() == before
    assert codes_on_disk(users_file) == {}


@pytest.mark.parametrize(("method", "path", "body"), OWNER_ROUTES)
def test_no_one_signed_in_is_refused_every_users_route(
    gateway: FastAPI, users_file: Path, method: str, path: str, body: dict[str, Any] | None
) -> None:
    before = users_file.read_bytes()
    assert browser(gateway).request(method, path, json=body).status_code == 401
    assert users_file.read_bytes() == before


def test_the_owner_sees_everyone_with_their_key_and_no_secret(alex: Any) -> None:
    resp = alex.get("/api/v1/users")
    assert resp.status_code == 200
    rows = {row["username"]: row for row in resp.json()["data"]["users"]}
    assert set(rows) == {"alex.morgan", "jamie.chen", "riley.park"}
    assert rows["alex.morgan"]["displayName"] == "Alex Morgan"
    assert rows["jamie.chen"]["role"] == "operator"
    assert rows["jamie.chen"]["agentKey"]["state"] in ("active", "unused")
    assert rows["jamie.chen"]["agentKey"]["actingRole"] == "operator"
    assert rows["riley.park"]["agentKey"] is None
    assert all(row["passwordSet"] and row["pendingCode"] is None and row["version"] for row in rows.values())
    assert "argon2" not in resp.text
    assert "hash" not in resp.text


def test_the_owner_adds_a_person_who_sets_their_own_password_with_the_code(
    gateway: FastAPI, alex: Any, users_file: Path
) -> None:
    resp = alex.post("/api/v1/users", json={"username": "priya.shah", "displayName": "Priya Shah", "role": "viewer"})
    assert resp.status_code == 201, resp.text
    data = resp.json()["data"]
    code = data["code"]
    assert len(code) == 14
    assert code[4] == code[9] == "-"
    assert data["user"]["passwordSet"] is False
    assert data["user"]["pendingCode"]["purpose"] == "invite"
    # The gateway keeps only the code's hash, and the person no password yet.
    assert "hash" not in users_on_disk(users_file)["priya.shah"]
    stored = codes_on_disk(users_file)["priya.shah"]
    assert code.replace("-", "") not in str(stored)
    assert stored["hash"].startswith("$argon2")
    # The list never shows the code again.
    assert code.replace("-", "") not in alex.get("/api/v1/users").text

    priya = browser(gateway)
    signed_in = welcome(priya, code, "priya-password-1")
    assert signed_in.status_code == 200, signed_in.text
    user = signed_in.json()["data"]["user"]
    assert (user["username"], user["role"]) == ("priya.shah", "viewer")
    assert "session=" in signed_in.headers.get("set-cookie", "")
    assert priya.get("/api/v1/auth/me").json()["data"]["role"] == "viewer"
    assert priya.get("/api/v1/users").status_code == 403
    row = person(alex, "priya.shah")
    assert row["passwordSet"] is True
    assert row["pendingCode"] is None
    assert codes_on_disk(users_file) == {}


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"username": "jamie.chen", "displayName": "Jamie Again", "role": "viewer"}, 409),
        ({"username": "../etc", "displayName": "X", "role": "viewer"}, 400),
        ({"username": "", "displayName": "X", "role": "viewer"}, 400),
        ({"username": "ok.name", "displayName": "   ", "role": "viewer"}, 400),
        ({"username": "ok.name", "displayName": "X", "role": "admin"}, 422),
    ],
)
def test_adding_a_taken_or_invalid_person_is_refused_and_nothing_changes(
    alex: Any, users_file: Path, body: dict[str, Any], status: int
) -> None:
    before = users_file.read_bytes()
    assert alex.post("/api/v1/users", json=body).status_code == status
    assert users_file.read_bytes() == before
    assert codes_on_disk(users_file) == {}


def test_the_only_owner_cannot_demote_or_remove_themselves(alex: Any, users_file: Path) -> None:
    before = users_file.read_bytes()
    version = person(alex, "alex.morgan")["version"]
    demote = alex.patch(f"/api/v1/users/alex.morgan?version={version}", json={"role": "operator"})
    assert problem(demote)[0] == 409
    assert problem(demote)[1:] == ONLY_OWNER
    remove = alex.delete(f"/api/v1/users/alex.morgan?version={version}")
    assert problem(remove) == (409, *ONLY_OWNER)
    assert users_file.read_bytes() == before
    assert alex.get("/api/v1/auth/me").status_code == 200


def test_with_two_owners_one_may_remove_the_other_and_then_themselves_is_refused(
    gateway: FastAPI, alex: Any, users_file: Path
) -> None:
    version = person(alex, "jamie.chen")["version"]
    assert alex.patch(f"/api/v1/users/jamie.chen?version={version}", json={"role": "owner"}).status_code == 200
    jamie = browser(gateway, "jamie.chen")
    version = person(alex, "jamie.chen")["version"]
    removed = alex.delete(f"/api/v1/users/jamie.chen?version={version}")
    assert removed.status_code == 200
    assert removed.json()["data"] == {"username": "jamie.chen", "sessionsEnded": 1, "signedOut": False}
    assert "jamie.chen" not in users_on_disk(users_file)
    assert jamie.get("/api/v1/auth/me").status_code == 401
    assert (
        browser(gateway)
        .post("/api/v1/auth/login", json={"username": "jamie.chen", "password": PASSWORDS["jamie.chen"]})
        .status_code
        == 401
    )
    version = person(alex, "alex.morgan")["version"]
    assert problem(alex.delete(f"/api/v1/users/alex.morgan?version={version}")) == (409, *ONLY_OWNER)


def test_an_owner_may_remove_themselves_when_another_owner_remains_and_is_signed_out(
    gateway: FastAPI, alex: Any, users_file: Path
) -> None:
    version = person(alex, "jamie.chen")["version"]
    assert alex.patch(f"/api/v1/users/jamie.chen?version={version}", json={"role": "owner"}).status_code == 200
    version = person(alex, "alex.morgan")["version"]
    resp = alex.delete(f"/api/v1/users/alex.morgan?version={version}")
    assert resp.status_code == 200
    assert resp.json()["data"]["signedOut"] is True
    assert "session=" in resp.headers.get("set-cookie", "")
    assert "alex.morgan" not in users_on_disk(users_file)
    assert alex.get("/api/v1/users").status_code == 401


def test_a_change_to_a_person_another_owner_changed_since_is_refused(alex: Any, users_file: Path) -> None:
    stale = person(alex, "jamie.chen")["version"]
    assert alex.patch(f"/api/v1/users/jamie.chen?version={stale}", json={"displayName": "Jamie C."}).status_code == 200
    before = users_file.read_bytes()
    for resp in (
        alex.patch(f"/api/v1/users/jamie.chen?version={stale}", json={"role": "viewer"}),
        alex.delete(f"/api/v1/users/jamie.chen?version={stale}"),
        alex.post(f"/api/v1/users/jamie.chen/reset?version={stale}"),
    ):
        assert problem(resp) == (
            409,
            "Changed just now",
            "Someone else changed Jamie C. just now. The list is updated; try again.",
        )
    assert users_file.read_bytes() == before
    assert codes_on_disk(users_file) == {}


def test_a_change_without_a_version_is_refused(alex: Any, users_file: Path) -> None:
    before = users_file.read_bytes()
    assert alex.patch("/api/v1/users/jamie.chen", json={"role": "viewer"}).status_code == 422
    assert alex.delete("/api/v1/users/jamie.chen").status_code == 422
    assert alex.post("/api/v1/users/jamie.chen/reset").status_code == 422
    assert users_file.read_bytes() == before


def test_a_change_to_someone_who_is_not_there_is_404(alex: Any) -> None:
    assert alex.patch("/api/v1/users/nobody?version=x", json={"role": "viewer"}).status_code == 404
    assert alex.delete("/api/v1/users/nobody?version=x").status_code == 404
    assert alex.post("/api/v1/users/nobody/reset?version=x").status_code == 404


def test_an_owner_cannot_reset_their_own_password(alex: Any, users_file: Path) -> None:
    before = users_file.read_bytes()
    version = person(alex, "alex.morgan")["version"]
    assert problem(alex.post(f"/api/v1/users/alex.morgan/reset?version={version}")) == (
        409,
        "Not for your own account",
        "Change your own password from the account menu.",
    )
    assert users_file.read_bytes() == before
    assert alex.get("/api/v1/auth/me").status_code == 200


def test_a_reset_ends_the_old_password_and_both_sessions_and_leaves_the_key(
    gateway: FastAPI, alex: Any, users_file: Path
) -> None:
    first, second = browser(gateway, "jamie.chen"), browser(gateway, "jamie.chen")
    version = person(alex, "jamie.chen")["version"]
    resp = alex.post(f"/api/v1/users/jamie.chen/reset?version={version}")
    assert resp.status_code == 200, resp.text
    code = resp.json()["data"]["code"]
    assert resp.json()["data"]["user"]["pendingCode"]["purpose"] == "reset"

    assert first.get("/api/v1/auth/me").status_code == 401
    assert second.get("/api/v1/auth/me").status_code == 401
    old = browser(gateway).post(
        "/api/v1/auth/login", json={"username": "jamie.chen", "password": PASSWORDS["jamie.chen"]}
    )
    assert old.status_code == 401
    record = users_on_disk(users_file)["jamie.chen"]
    assert "hash" not in record
    assert record["agent_keys"] == [KEY]
    assert record["role"] == "operator"
    # The owner's own session is untouched.
    assert alex.get("/api/v1/auth/me").status_code == 200

    jamie = browser(gateway)
    assert welcome(jamie, code, "jamie-password-2").status_code == 200
    assert jamie.get("/api/v1/auth/me").json()["data"]["role"] == "operator"
    assert users_on_disk(users_file)["jamie.chen"]["agent_keys"] == [KEY]


def test_removing_a_person_withdraws_their_code(gateway: FastAPI, alex: Any, users_file: Path) -> None:
    code = alex.post(
        "/api/v1/users", json={"username": "priya.shah", "displayName": "Priya Shah", "role": "viewer"}
    ).json()["data"]["code"]
    version = person(alex, "priya.shah")["version"]
    assert alex.delete(f"/api/v1/users/priya.shah?version={version}").status_code == 200
    assert codes_on_disk(users_file) == {}
    assert welcome(browser(gateway), code, "priya-password-1").status_code == 401
    assert "priya.shah" not in users_on_disk(users_file)


def test_a_role_change_counts_at_the_persons_next_request(gateway: FastAPI, alex: Any) -> None:
    jamie = browser(gateway, "jamie.chen")
    version = person(alex, "jamie.chen")["version"]
    resp = alex.patch(f"/api/v1/users/jamie.chen?version={version}", json={"role": "viewer"})
    assert resp.status_code == 200
    assert resp.json()["data"]["role"] == "viewer"
    assert resp.json()["data"]["agentKey"]["actingRole"] == "viewer"
    assert jamie.get("/api/v1/auth/me").json()["data"]["role"] == "viewer"
