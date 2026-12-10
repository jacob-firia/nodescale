# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The users file is read through one stat per call and parsed again only when it changed."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest

from src.cli.auth.usermgr import UserManager
from src.core.auth.exceptions import InvalidCredentialsException
from src.core.auth.roles import Role
from src.core.auth.user_changes import LastOwnerError, UsersUnreadableError
from src.infrastructure.auth.file_user_repository import FileUserRepository
from src.infrastructure.auth.users_file_auth import users_file_auth

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


def _write(path: Path, users: dict) -> None:  # type: ignore[type-arg]
    path.write_text(json.dumps(users))


def test_a_legacy_record_reads_with_its_role(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _write(path, {"a": {"hash": "h", "is_admin": True}, "b": {"hash": "h", "is_admin": False}})
    repo = FileUserRepository(path)
    assert repo.get("a") == {"hash": "h", "is_admin": True, "role": "owner"}
    assert repo.get("b") == {"hash": "h", "is_admin": False, "role": "operator"}
    assert repo.get("nobody") is None


def test_an_unchanged_file_is_not_parsed_again(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _write(path, {"a": {"hash": "h"}})
    repo = FileUserRepository(path)
    repo.load()
    with patch("src.infrastructure.auth.file_user_repository.load_users_from_file") as reread:
        for _ in range(5):
            repo.get("a")
    reread.assert_not_called()


def test_a_change_from_the_command_line_is_seen_without_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    cli = UserManager(path)
    cli.add_user("dana", "pw", Role.OPERATOR)
    manager = users_file_auth(path)
    assert manager.verify_credentials("dana", "pw")["role"] == "operator"

    cli.add_user("eli", "pw2", Role.VIEWER)
    cli.set_role("dana", Role.VIEWER)
    assert manager.verify_credentials("eli", "pw2")["role"] == "viewer"
    assert manager.current_record("dana")["role"] == "viewer"  # type: ignore[index]

    cli.delete_user("dana")
    assert manager.current_record("dana") is None
    with pytest.raises(InvalidCredentialsException):
        manager.verify_credentials("dana", "pw")


def test_an_unreadable_file_keeps_the_last_good_copy(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _write(path, {"a": {"hash": "h", "role": "viewer"}})
    repo = FileUserRepository(path)
    assert repo.get("a") is not None
    path.write_text("{ half a file")
    assert repo.get("a") == {"hash": "h", "role": "viewer", "is_admin": False}
    _write(path, {"b": {"hash": "h"}})
    assert repo.get("a") is None
    assert repo.get("b") is not None


def test_a_removed_file_reads_as_no_users(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _write(path, {"a": {"hash": "h"}})
    repo = FileUserRepository(path)
    assert repo.load()
    path.unlink()
    assert repo.load() == {}


def test_a_damaged_file_with_no_good_copy_yet_is_refused_never_read_as_no_users(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    path.write_text("{ half a file")
    repo = FileUserRepository(path)
    with pytest.raises(UsersUnreadableError, match="could not be read"):
        repo.load()
    with pytest.raises(UsersUnreadableError):
        repo.get("a")


def test_an_update_of_a_damaged_file_is_refused_and_leaves_it_alone(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _write(path, {"a": {"hash": "h", "role": "owner"}})
    repo = FileUserRepository(path)
    assert repo.get("a") is not None
    path.write_text("{ half a file")
    with pytest.raises(UsersUnreadableError):
        repo.update(lambda users: {**users, "x": {"hash": "h", "role": "owner"}})
    assert path.read_text() == "{ half a file"


def test_an_update_is_read_back_at_once(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _write(path, {"a": {"hash": "h", "role": "owner"}})
    repo = FileUserRepository(path)
    assert repo.get("b") is None
    saved = repo.update(lambda users: {**users, "b": {"hash": "h", "role": "viewer"}})
    assert set(saved) == {"a", "b"}
    assert repo.get("b") == {"hash": "h", "role": "viewer", "is_admin": False}


def test_an_update_that_removes_the_last_owner_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _write(path, {"a": {"hash": "h", "role": "owner"}, "b": {"hash": "h", "role": "viewer"}})
    before = path.read_bytes()
    repo = FileUserRepository(path)
    with pytest.raises(LastOwnerError):
        repo.update(lambda users: {"b": users["b"]})
    with pytest.raises(LastOwnerError):
        repo.update(lambda users: {**users, "a": {**users["a"], "role": "operator", "is_admin": False}})
    assert path.read_bytes() == before
