# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``gw-usermgr`` writes a role on every user, and reads one from a record written before roles."""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING

import pytest

from src.cli.auth import usermgr
from src.core.auth.roles import role_of

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


def _run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> None:
    monkeypatch.setattr(sys, "argv", ["gw-usermgr", *argv])
    usermgr.main()


def _record(users_file: Path, user: str) -> dict[str, object]:
    return json.loads(users_file.read_text())[user]


@pytest.mark.parametrize("role", ["owner", "operator", "viewer"])
def test_add_with_role_stores_it_and_the_matching_admin_flag(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, role: str
) -> None:
    users = tmp_path / "users.json"
    _run(monkeypatch, str(users), "add", "--user", "eve", "--password", "pw", "--role", role)
    record = _record(users, "eve")
    assert record["role"] == role
    assert record["is_admin"] is (role == "owner")
    assert role_of(record).value == role


def test_add_without_a_role_is_operator(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    users = tmp_path / "users.json"
    _run(monkeypatch, str(users), "add", "--user", "bob", "--password", "pw")
    assert _record(users, "bob")["role"] == "operator"
    assert _record(users, "bob")["is_admin"] is False


def test_admin_flag_still_means_owner(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    users = tmp_path / "users.json"
    _run(monkeypatch, str(users), "add", "--user", "root", "--password", "pw", "--admin")
    assert _record(users, "root")["role"] == "owner"
    assert _record(users, "root")["is_admin"] is True


def test_admin_and_role_together_are_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        _run(
            monkeypatch,
            str(tmp_path / "u.json"),
            "add",
            "--user",
            "x",
            "--password",
            "pw",
            "--admin",
            "--role",
            "viewer",
        )


def test_an_unknown_role_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        _run(monkeypatch, str(tmp_path / "u.json"), "add", "--user", "x", "--password", "pw", "--role", "admin")


def test_role_reads_a_record_written_before_roles(tmp_path: Path) -> None:
    users = tmp_path / "users.json"
    users.write_text(json.dumps({"a": {"hash": "h", "is_admin": True}, "b": {"hash": "h", "is_admin": False}}))
    manager = usermgr.UserManager(users)
    assert manager.role("a") == "owner"
    assert manager.role("b") == "operator"
    assert manager.role("nobody") is None
    assert manager.is_admin("a") is True
    assert manager.is_admin("b") is False

