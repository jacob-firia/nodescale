# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for auth rules (pure utility functions)."""

from __future__ import annotations

import contextlib
import json
import stat
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from src.core.auth.user_changes import LastOwnerError, UsersUnreadableError, check_an_owner_remains
from src.infrastructure.auth.auth_rules import (
    load_users_from_file,
    save_users_to_file,
    update_users_file,
    with_role,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.unit


def _make_users_file(content: dict | None = None) -> tuple[Path, tempfile.TemporaryDirectory]:  # type: ignore[type-arg]
    """Create a temporary users.json file and return (path, tmpdir).

    Caller is responsible for cleaning up tmpdir.
    """
    tmpdir = tempfile.TemporaryDirectory()
    path = Path(tmpdir.name) / "users.json"
    if content is not None:
        path.write_text(json.dumps(content))
    return path, tmpdir


class TestLoadUsersFromFile:
    """Tests for load_users_from_file."""

    def test_returns_empty_dict_when_file_missing(self, tmp_path: Path) -> None:
        path = tmp_path / "nonexistent_users.json"
        result = load_users_from_file(path)
        assert result == {}

    def test_loads_valid_users_file(self) -> None:
        users = {"admin": {"hash": "somehash", "is_admin": True}}
        path, tmpdir = _make_users_file(users)
        try:
            result = load_users_from_file(path)
            assert result == users
        finally:
            tmpdir.cleanup()

    def test_loads_multiple_users(self) -> None:
        users = {
            "alice": {"hash": "hash_a", "is_admin": True},
            "bob": {"hash": "hash_b", "is_admin": False},
        }
        path, tmpdir = _make_users_file(users)
        try:
            result = load_users_from_file(path)
            assert len(result) == 2
            assert "alice" in result
            assert "bob" in result
        finally:
            tmpdir.cleanup()

    def test_loads_empty_users_file(self) -> None:
        path, tmpdir = _make_users_file({})
        try:
            result = load_users_from_file(path)
            assert result == {}
        finally:
            tmpdir.cleanup()


class TestSaveUsersToFile:
    """Tests for save_users_to_file."""

    def test_saves_users_as_valid_json(self) -> None:
        tmpdir = tempfile.TemporaryDirectory()
        path = Path(tmpdir.name) / "users.json"
        try:
            users = {"admin": {"hash": "abc123", "is_admin": True}}
            save_users_to_file(path, users)
            loaded = json.loads(path.read_text())
            assert loaded == {"admin": {"hash": "abc123", "is_admin": True, "role": "owner"}}
        finally:
            tmpdir.cleanup()

    def test_save_then_load_roundtrip(self) -> None:
        tmpdir = tempfile.TemporaryDirectory()
        path = Path(tmpdir.name) / "users.json"
        try:
            users = {"operator": {"hash": "xyz", "is_admin": False, "display_name": "Ops User"}}
            save_users_to_file(path, users)
            result = load_users_from_file(path)
            assert result == {"operator": {**users["operator"], "role": "operator"}}
        finally:
            tmpdir.cleanup()

    def test_overwrites_existing_file(self) -> None:
        users_v1 = {"user1": {"hash": "h1", "is_admin": False}}
        users_v2 = {"user2": {"hash": "h2", "is_admin": True}}
        path, tmpdir = _make_users_file(users_v1)
        try:
            save_users_to_file(path, users_v2)
            result = load_users_from_file(path)
            assert result == {"user2": {"hash": "h2", "is_admin": True, "role": "owner"}}
            assert "user1" not in result
        finally:
            tmpdir.cleanup()

    def test_saves_with_indentation(self) -> None:
        """Saved file uses pretty-printed JSON (indent=2)."""
        tmpdir = tempfile.TemporaryDirectory()
        path = Path(tmpdir.name) / "users.json"
        try:
            save_users_to_file(path, {"a": {"hash": "b"}})
            raw = path.read_text()
            # indent=2 means newlines are present
            assert "\n" in raw
        finally:
            tmpdir.cleanup()


class TestRecordsCarryTheirRole:
    """Every record read or saved names its role; a legacy record's is read from is_admin."""

    @pytest.mark.parametrize(
        ("record", "role", "is_admin"),
        [
            ({"hash": "h", "is_admin": True}, "owner", True),
            ({"hash": "h", "is_admin": False}, "operator", False),
            ({"hash": "h"}, "operator", False),
            ({"hash": "h", "role": "viewer"}, "viewer", False),
            ({"hash": "h", "role": "owner", "is_admin": False}, "owner", True),
            ({"hash": "h", "role": "viewer", "is_admin": True}, "viewer", False),
        ],
    )
    def test_with_role(self, record: dict, role: str, is_admin: bool) -> None:  # type: ignore[type-arg]
        assert with_role(record) == {**record, "role": role, "is_admin": is_admin}

    def test_a_save_writes_role_and_is_admin_true_only_for_an_owner(self, tmp_path: Path) -> None:
        path = tmp_path / "users.json"
        save_users_to_file(path, {"o": {"hash": "1", "role": "owner"}, "p": {"hash": "2", "role": "operator"}})
        stored = json.loads(path.read_text())
        assert stored == {
            "o": {"hash": "1", "role": "owner", "is_admin": True},
            "p": {"hash": "2", "role": "operator", "is_admin": False},
        }


class TestAtomicSave:
    """The server and gw-usermgr both write the file, so a save replaces it in one rename."""

    def test_a_save_leaves_no_temporary_file(self, tmp_path: Path) -> None:
        path = tmp_path / "users.json"
        save_users_to_file(path, {"a": {"hash": "1"}})
        save_users_to_file(path, {"b": {"hash": "2"}})
        assert sorted(p.name for p in tmp_path.iterdir()) == ["users.json"]

    def test_a_save_replaces_the_file_rather_than_rewriting_it(self, tmp_path: Path) -> None:
        """A reader holding the old file keeps reading the old file whole."""
        path = tmp_path / "users.json"
        save_users_to_file(path, {"a": {"hash": "1"}})
        with path.open() as before:
            save_users_to_file(path, {"b": {"hash": "2"}})
            assert json.load(before) == {"a": {"hash": "1", "role": "operator", "is_admin": False}}
        assert "b" in json.loads(path.read_text())

    def test_a_failed_save_keeps_the_old_file(self, tmp_path: Path) -> None:
        path = tmp_path / "users.json"
        save_users_to_file(path, {"a": {"hash": "1"}})
        with pytest.raises(TypeError):
            save_users_to_file(path, {"b": {"hash": object()}})
        assert "a" in json.loads(path.read_text())
        assert sorted(p.name for p in tmp_path.iterdir()) == ["users.json"]

    def test_a_new_file_is_its_owners_only_and_a_replaced_one_keeps_its_mode(self, tmp_path: Path) -> None:
        path = tmp_path / "users.json"
        save_users_to_file(path, {"a": {"hash": "1"}})
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        path.chmod(0o640)
        save_users_to_file(path, {"b": {"hash": "2"}})
        assert stat.S_IMODE(path.stat().st_mode) == 0o640


class TestADamagedFileIsRefused:
    """A users file that exists but holds no users raises; it never reads as an empty gateway."""

    @pytest.mark.parametrize(
        ("content", "reason"),
        [
            (b"{ half a file", "not JSON"),
            (b"[]", "does not hold an object of users"),
            (b"null", "does not hold an object of users"),
            (b'{"a": 1}', "the record of 'a' is not an object"),
            (b"\xff\xfe{}", "could not be read"),
        ],
    )
    def test_refused(self, tmp_path: Path, content: bytes, reason: str) -> None:
        path = tmp_path / "users.json"
        path.write_bytes(content)
        with pytest.raises(UsersUnreadableError, match=reason) as caught:
            load_users_from_file(path)
        assert str(path) in str(caught.value)

    def test_an_unreadable_file_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "users.json"
        path.mkdir()
        with pytest.raises(UsersUnreadableError):
            load_users_from_file(path)


class TestUpdateUsersFile:
    def test_the_change_sees_the_file_and_its_result_is_saved(self, tmp_path: Path) -> None:
        path = tmp_path / "users.json"
        save_users_to_file(path, {"o": {"hash": "h", "role": "owner"}})
        seen: list[dict] = []  # type: ignore[type-arg]

        def change(users: dict) -> dict:  # type: ignore[type-arg]
            seen.append(users)
            return {**users, "v": {"hash": "h", "role": "viewer"}}

        update_users_file(path, change)
        assert set(seen[0]) == {"o"}
        assert set(load_users_from_file(path)) == {"o", "v"}

    def test_a_change_that_raises_writes_nothing(self, tmp_path: Path) -> None:
        path = tmp_path / "users.json"
        save_users_to_file(path, {"o": {"hash": "h", "role": "owner"}})
        before = path.read_bytes()

        def change(_: dict) -> dict:  # type: ignore[type-arg]
            raise ValueError("no")

        with pytest.raises(ValueError, match="no"):
            update_users_file(path, change)
        assert path.read_bytes() == before

    def test_a_change_cannot_alter_the_copy_the_owner_check_reads(self, tmp_path: Path) -> None:
        """A change that empties the dict it was given, in place, is still checked against the file's owners."""
        path = tmp_path / "users.json"
        save_users_to_file(path, {"o": {"hash": "h", "role": "owner"}})

        def change(users: dict) -> dict:  # type: ignore[type-arg]
            users.clear()
            return users

        with pytest.raises(LastOwnerError):
            update_users_file(path, change)
        assert set(load_users_from_file(path)) == {"o"}

    def test_the_lock_is_held_for_the_whole_change(self, tmp_path: Path) -> None:
        path = tmp_path / "users.json"
        events: list[str] = []

        @contextlib.contextmanager
        def lock(_: Path) -> Iterator[None]:
            events.append("lock")
            yield
            events.append("unlock")

        def change(users: dict) -> dict:  # type: ignore[type-arg]
            events.append("change")
            return users

        update_users_file(path, change, lock=lock)
        assert events == ["lock", "change", "unlock"]


class TestAnOwnerRemains:
    @pytest.mark.parametrize(
        ("before", "after"),
        [
            ({}, {}),
            ({"a": {"role": "viewer"}}, {}),
            ({"o": {"role": "owner"}}, {"o": {"role": "owner"}, "p": {"role": "owner"}}),
            ({"o": {"role": "owner"}, "p": {"role": "owner"}}, {"p": {"role": "owner"}}),
            ({"o": {"role": "owner"}}, {"p": {"is_admin": True}}),
        ],
    )
    def test_allowed(self, before: dict, after: dict) -> None:  # type: ignore[type-arg]
        check_an_owner_remains(before, after)

    @pytest.mark.parametrize(
        "after",
        [{}, {"o": {"role": "operator"}}, {"o": {"is_admin": False}}, {"o": {}}, {"p": {"role": "viewer"}}],
    )
    @pytest.mark.parametrize("owner", [{"role": "owner"}, {"is_admin": True}])
    def test_refused(self, owner: dict, after: dict) -> None:  # type: ignore[type-arg]
        with pytest.raises(LastOwnerError, match="o is the only owner"):
            check_an_owner_remains({"o": owner}, after)
