# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""gw-usermgr: roles on add, set-role, and files written with both role and is_admin."""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest

from src.cli.auth import usermgr
from src.core.auth.roles import Role

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


def _run(*args: str) -> None:
    with patch.object(sys, "argv", ["gw-usermgr", *args]):
        usermgr.main()


def _users(path: Path) -> dict:  # type: ignore[type-arg]
    return json.loads(path.read_text())  # type: ignore[no-any-return]


@pytest.mark.parametrize(
    ("flags", "role", "is_admin"),
    [
        ([], "operator", False),
        (["--role", "viewer"], "viewer", False),
        (["--role", "operator"], "operator", False),
        (["--role", "owner"], "owner", True),
        (["--admin"], "owner", True),
        (["--admin", "--role", "owner"], "owner", True),
    ],
)
def test_add_writes_the_role_and_is_admin(tmp_path: Path, flags: list[str], role: str, is_admin: bool) -> None:
    path = tmp_path / "users.json"
    _run(str(path), "add", "--user", "dana", "--password", "pw", *flags)
    record = _users(path)["dana"]
    assert (record["role"], record["is_admin"]) == (role, is_admin)


def test_admin_with_another_role_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        _run(str(tmp_path / "users.json"), "add", "--user", "d", "--password", "pw", "--admin", "--role", "viewer")


def test_an_unknown_role_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        _run(str(tmp_path / "users.json"), "add", "--user", "d", "--password", "pw", "--role", "admin")


def test_set_role_keeps_the_password(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _run(str(path), "add", "--user", "owen", "--password", "pw", "--role", "owner")
    _run(str(path), "add", "--user", "dana", "--password", "pw", "--role", "owner")
    before = _users(path)["dana"]["hash"]
    _run(str(path), "set-role", "--user", "dana", "--role", "viewer")
    after = _users(path)["dana"]
    assert after["hash"] == before
    assert (after["role"], after["is_admin"]) == ("viewer", False)
    assert usermgr.UserManager(path).verify_user("dana", "pw")


def test_set_role_of_a_missing_user_fails(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _run(str(path), "create")
    with pytest.raises(SystemExit):
        _run(str(path), "set-role", "--user", "nobody", "--role", "viewer")


def test_a_legacy_file_is_read_and_rewritten_with_roles(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    path.write_text(json.dumps({"old": {"hash": "h", "is_admin": True}, "plain": {"hash": "h"}}))
    manager = usermgr.UserManager(path)
    assert manager.role("old") is Role.OWNER
    assert manager.role("plain") is Role.OPERATOR
    _run(str(path), "add", "--user", "new", "--password", "pw", "--role", "viewer")
    stored = _users(path)
    assert stored["old"]["role"] == "owner"
    assert stored["plain"] == {"hash": "h", "role": "operator", "is_admin": False}


def _status(path: Path, *args: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    """Run gw-usermgr; its exit status and what it printed to stderr."""
    try:
        usermgr.main([str(path), *args])
        status = 0
    except SystemExit as exc:
        status = exc.code if isinstance(exc.code, int) else 1
    return status, capsys.readouterr().err


def test_adding_an_existing_user_keeps_their_role_and_other_fields(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    path.write_text(json.dumps({"o": {"hash": "h", "role": "owner"}, "v": {"hash": "h", "role": "viewer", "x": 1}}))
    _run(str(path), "add", "--user", "v", "--password", "new")
    record = _users(path)["v"]
    assert (record["role"], record["x"]) == ("viewer", 1)
    assert record["hash"] != "h"


LAST_OWNER = "is the only owner. Make another owner first; if you are locked out, use gw-setup-code."


class TestTheLastOwnerStays:
    """Each way gw-usermgr could leave a gateway that has an owner with none is refused, and the file kept."""

    @pytest.mark.parametrize(
        "args",
        [
            ("del", "--user", "o"),
            ("set-role", "--user", "o", "--role", "operator"),
            ("set-role", "--user", "o", "--role", "viewer"),
            ("add", "--user", "o", "--password", "pw", "--role", "viewer"),
            ("add", "--user", "o", "--password", "pw", "--role", "operator"),
        ],
    )
    @pytest.mark.parametrize(
        "owner", [{"hash": "h", "role": "owner"}, {"hash": "h", "is_admin": True}], ids=["role", "legacy-is_admin"]
    )
    def test_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], args: tuple[str, ...], owner: dict[str, object]
    ) -> None:
        path = tmp_path / "users.json"
        path.write_text(json.dumps({"o": owner, "v": {"hash": "h", "role": "viewer"}}))
        before = path.read_bytes()
        status, err = _status(path, *args, capsys=capsys)
        assert status == 1
        assert f"o {LAST_OWNER}" in err
        assert path.read_bytes() == before

    def test_with_a_second_owner_the_first_may_go(self, tmp_path: Path) -> None:
        path = tmp_path / "users.json"
        path.write_text(json.dumps({"o": {"hash": "h", "role": "owner"}, "p": {"hash": "h", "role": "owner"}}))
        _run(str(path), "del", "--user", "o")
        assert set(_users(path)) == {"p"}

    def test_a_gateway_with_no_owner_may_still_change(self, tmp_path: Path) -> None:
        path = tmp_path / "users.json"
        path.write_text(json.dumps({"a": {"hash": "h", "role": "operator"}, "b": {"hash": "h", "role": "viewer"}}))
        _run(str(path), "del", "--user", "a")
        _run(str(path), "set-role", "--user", "b", "--role", "operator")
        assert _users(path) == {"b": {"hash": "h", "role": "operator", "is_admin": False}}


DAMAGED = ["{ half a file", "[]", '"text"', '{"a": "not a record"}', "\xff\xfe"]


class TestADamagedFileIsNeverWritten:
    """A users file that does not parse is refused by every command, and its bytes are left alone."""

    @pytest.mark.parametrize("content", DAMAGED, ids=["truncated", "list", "string", "bad-record", "not-utf8"])
    @pytest.mark.parametrize(
        "args",
        [
            ("add", "--user", "x", "--password", "pw", "--role", "owner"),
            ("set-role", "--user", "a", "--role", "owner"),
            ("del", "--user", "a"),
            ("create",),
            ("verify", "--user", "a", "--password", "pw"),
        ],
    )
    def test_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str, args: tuple[str, ...]
    ) -> None:
        path = tmp_path / "users.json"
        path.write_bytes(content.encode("latin-1"))
        before = path.read_bytes()
        status, err = _status(path, *args, capsys=capsys)
        assert status == 1
        assert "could not be read" in err or "already exists" in err
        assert path.read_bytes() == before
        assert sorted(p.name for p in tmp_path.iterdir()) == ["users.json"]


def test_a_missing_user_is_refused_and_nothing_written(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "users.json"
    path.write_text(json.dumps({"o": {"hash": "h", "role": "owner"}}))
    before = path.read_bytes()
    for args in (("del", "--user", "nobody"), ("set-role", "--user", "nobody", "--role", "viewer")):
        status, err = _status(path, *args, capsys=capsys)
        assert status == 1
        assert "nobody" in err
    assert path.read_bytes() == before


def test_the_last_owner_is_named_as_people_know_them(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "users.json"
    path.write_text(json.dumps({"alex.morgan": {"hash": "h", "role": "owner", "display_name": "Alex Morgan"}}))
    for args in (("del", "--user", "alex.morgan"), ("set-role", "--user", "alex.morgan", "--role", "operator")):
        status, err = _status(path, *args, capsys=capsys)
        assert status == 1
        assert (
            "Error: Alex Morgan is the only owner. Make another owner first; if you are locked out, use gw-setup-code."
            in err
        )
    assert _status(path, "remove", "--user", "alex.morgan", capsys=capsys)[0] == 2  # a mistyped subcommand
