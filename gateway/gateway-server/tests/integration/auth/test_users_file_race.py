# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Two writers of the users file at once: every change is kept, and the last owner is never removed.

The server and ``gw-usermgr`` both write the users file. Each writer here runs
in a process of its own and is held, after reading the file, until the other
has read it too (``_race_writers``). With the users file's lock the second
writer cannot read until the first has saved, so both changes are kept. The
planted cases swap in a lock that does nothing and show the same race losing
a change, so a green run here means the lock is what keeps the writes.
"""

from __future__ import annotations

import fcntl
import json
import multiprocessing
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from src.infrastructure.auth.auth_rules import users_file_lock
from src.infrastructure.auth.file_user_repository import FileUserRepository
from src.infrastructure.auth.pending_codes_store import pending_codes_path
from tests.integration.auth import _race_writers

pytestmark = pytest.mark.integration

PASSWORD = "a-long-password"  # noqa: S105 — test-only credential
WAIT_S = 1.5  # how long a writer holds after reading, waiting for the other to read
# Without the lock the wait ends as soon as the other has read, so a long one costs nothing and
# keeps the planted race from being missed when one process is slow to start.
NOOP_WAIT_S = 10.0
TIMEOUT_S = 60.0


def _write(path: Path, users: dict[str, Any]) -> None:
    path.write_text(json.dumps(users))


def _users(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text())  # type: ignore[no-any-return]


def _owners(path: Path) -> set[str]:
    return {name for name, record in _users(path).items() if record.get("role") == "owner"}


def _race(*writers: tuple[Any, tuple[Any, ...]], noop_lock: bool) -> list[tuple[str, int, str]]:
    """Start two writers at once, each held after reading until the other has read; their results."""
    ctx = multiprocessing.get_context("spawn")
    first, second = ctx.Event(), ctx.Event()
    out = ctx.Queue()
    (fa, aa), (fb, ab) = writers
    wait = NOOP_WAIT_S if noop_lock else WAIT_S
    procs = [
        ctx.Process(target=fa, args=(*aa, first, second, wait, noop_lock, out)),
        ctx.Process(target=fb, args=(*ab, second, first, wait, noop_lock, out)),
    ]
    for p in procs:
        p.start()
    results = [out.get(timeout=TIMEOUT_S) for _ in procs]
    for p in procs:
        p.join(TIMEOUT_S)
        assert p.exitcode == 0, f"writer process failed: {p.exitcode}"
    return sorted(results)


def _adds(path: Path) -> tuple[tuple[Any, tuple[Any, ...]], ...]:
    return (
        (_race_writers.repository_add, (path, "from-server")),
        (_race_writers.cli, (path, ["add", "--user", "from-cli", "--password", PASSWORD, "--role", "viewer"])),
    )


def test_the_server_and_gw_usermgr_writing_at_once_keep_both_changes(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _write(path, {"owner": {"hash": "h", "role": "owner"}})
    results = _race(*_adds(path), noop_lock=False)
    assert [status for _, status, _ in results] == [0, 0]
    assert set(_users(path)) == {"owner", "from-server", "from-cli"}


def test_two_repository_writers_at_once_keep_both_changes(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _write(path, {"owner": {"hash": "h", "role": "owner"}})
    _race(
        (_race_writers.repository_add, (path, "a")),
        (_race_writers.repository_add, (path, "b")),
        noop_lock=False,
    )
    assert set(_users(path)) == {"owner", "a", "b"}


def test_racing_removals_of_the_last_two_owners_leave_one(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _write(path, {"a": {"hash": "h", "role": "owner"}, "b": {"hash": "h", "role": "owner"}, "v": {"hash": "h"}})
    results = _race(
        (_race_writers.cli, (path, ["del", "--user", "a"])),
        (_race_writers.cli, (path, ["del", "--user", "b"])),
        noop_lock=False,
    )
    statuses = sorted(status for _, status, _ in results)
    assert statuses == [0, 1]
    refused = next(err for _, status, err in results if status == 1)
    assert "is the only owner. Make another owner first; if you are locked out, use gw-setup-code." in refused
    assert len(_owners(path)) == 1
    assert "v" in _users(path)


def test_racing_demotions_of_the_last_two_owners_leave_one(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _write(path, {"a": {"hash": "h", "role": "owner"}, "b": {"hash": "h", "role": "owner"}})
    results = _race(
        (_race_writers.cli, (path, ["set-role", "--user", "a", "--role", "operator"])),
        (_race_writers.cli, (path, ["set-role", "--user", "b", "--role", "viewer"])),
        noop_lock=False,
    )
    assert sorted(status for _, status, _ in results) == [0, 1]
    assert len(_owners(path)) == 1


class TestPlantedNoLock:
    """The same races with a lock that does nothing: they must go wrong, or the tests above prove nothing."""

    def test_a_change_is_lost(self, tmp_path: Path) -> None:
        path = tmp_path / "users.json"
        _write(path, {"owner": {"hash": "h", "role": "owner"}})
        _race(*_adds(path), noop_lock=True)
        kept = set(_users(path))
        assert "owner" in kept
        assert len(kept & {"from-server", "from-cli"}) == 1, f"no change was lost without the lock: {kept}"

    def test_both_removals_pass_and_one_is_undone(self, tmp_path: Path) -> None:
        path = tmp_path / "users.json"
        _write(path, {"a": {"hash": "h", "role": "owner"}, "b": {"hash": "h", "role": "owner"}})
        results = _race(
            (_race_writers.cli, (path, ["del", "--user", "a"])),
            (_race_writers.cli, (path, ["del", "--user", "b"])),
            noop_lock=True,
        )
        assert [status for _, status, _ in results] == [0, 0]
        # Each removal saw the other owner still there, and the second save kept the first's owner:
        # one of them is back, which is the lost write itself.
        assert len(_owners(path)) == 1
        assert set(_users(path)) in ({"a"}, {"b"})


def _gw_usermgr() -> str:
    binary = Path(sys.executable).parent / "gw-usermgr"
    assert binary.exists(), f"gw-usermgr is not installed beside {sys.executable}"
    return str(binary)


def test_the_installed_gw_usermgr_waits_for_the_lock_and_keeps_every_change(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _write(path, {"owner": {"hash": "h", "role": "owner"}})
    for name in ("first", "second"):
        with users_file_lock(path):
            proc = subprocess.Popen(  # noqa: S603 — the project's own console script, fixed arguments
                [_gw_usermgr(), str(path), "add", "--user", name, "--password", PASSWORD, "--role", "viewer"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            time.sleep(WAIT_S)
            assert proc.poll() is None, "gw-usermgr wrote while another writer held the lock"
            assert name not in _users(path)
        _, err = proc.communicate(timeout=TIMEOUT_S)
        assert proc.returncode == 0, err.decode()
        assert name in _users(path)
    assert set(_users(path)) == {"owner", "first", "second"}


def test_the_lock_is_the_folder_and_shuts_out_a_second_locker(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    with users_file_lock(path):
        fd = os.open(tmp_path, os.O_RDONLY)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(fd)
    assert list(tmp_path.iterdir()) == [], "taking the lock created a file"


def test_every_reader_sees_a_locked_write_at_its_next_read(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _write(path, {"owner": {"hash": "h", "role": "owner"}})
    readers = [FileUserRepository(path) for _ in range(3)]
    assert all(r.get("new") is None for r in readers)
    FileUserRepository(path).update(lambda users: {**users, "new": {"hash": "h", "role": "viewer"}})
    assert all(r.get("new") == {"hash": "h", "role": "viewer", "is_admin": False} for r in readers)


def test_two_owners_adding_people_at_once_keep_both_people_and_both_codes(tmp_path: Path) -> None:
    """The pending codes are written inside the users change, so they are kept the same way."""
    path = tmp_path / "users.json"
    _write(path, {"owner": {"hash": "h", "role": "owner"}})
    _race(
        (_race_writers.people_add, (path, "priya")),
        (_race_writers.people_add, (path, "sam")),
        noop_lock=False,
    )
    assert set(_users(path)) == {"owner", "priya", "sam"}
    assert set(json.loads(pending_codes_path(path).read_text())) == {"priya", "sam"}


def test_the_users_page_and_gw_usermgr_writing_at_once_keep_both_changes(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _write(path, {"owner": {"hash": "h", "role": "owner"}})
    results = _race(
        (_race_writers.people_add, (path, "from-page")),
        (_race_writers.cli, (path, ["add", "--user", "from-cli", "--password", PASSWORD, "--role", "viewer"])),
        noop_lock=False,
    )
    assert [status for _, status, _ in results] == [0, 0]
    assert set(_users(path)) == {"owner", "from-page", "from-cli"}


def test_two_owners_removing_each_other_on_the_users_page_leave_one(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    _write(path, {"a": {"hash": "h", "role": "owner"}, "b": {"hash": "h", "role": "owner"}, "v": {"hash": "h"}})
    results = _race(
        (_race_writers.people_remove, (path, "a")),
        (_race_writers.people_remove, (path, "b")),
        noop_lock=False,
    )
    assert sorted(status for _, status, _ in results) == [0, 1]
    assert len(_owners(path)) == 1
    assert "v" in _users(path)
