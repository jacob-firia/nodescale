# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Users-file writers for the race test, each run in a process of its own.

A process target takes its arguments by position, so the flag that picks the
no-op lock is a positional bool here.

A writer is told, through ``update_users_file``'s test-only ``between`` hook, to
stop after it has read the file and wait for the other writer to have read it
too. With the real lock the other writer cannot read until the first has
written, so the wait runs out and the writes happen one after the other. With
a lock that does nothing, both read the same file and the second write undoes
the first. ``noop_lock`` swaps that lock in through the same hook point.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import io
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from src.cli.auth import usermgr
from src.core.auth.use_cases.people_service import PeopleService
from src.core.auth.user_changes import LastOwnerError
from src.infrastructure.auth import auth_rules, file_user_repository
from src.infrastructure.auth.auth_rules import pwd_context
from src.infrastructure.auth.file_user_repository import FileUserRepository
from src.infrastructure.auth.pending_codes_store import PendingCodesStore, pending_codes_path
from src.infrastructure.auth.session_store import SessionStore

if TYPE_CHECKING:
    from multiprocessing.queues import Queue
    from multiprocessing.synchronize import Event
    from pathlib import Path


@contextlib.contextmanager
def _no_lock(_users_file: Path) -> Any:
    yield


def _patched(read: Event, other_read: Event, wait_s: float, noop_lock: bool) -> Any:  # noqa: FBT001
    def between(_users: dict[str, Any]) -> None:
        read.set()
        other_read.wait(wait_s)

    return functools.partial(auth_rules.update_users_file, between=between, lock=_no_lock if noop_lock else None)


def repository_add(
    path: Path,
    name: str,
    read: Event,
    other_read: Event,
    wait_s: float,
    noop_lock: bool,  # noqa: FBT001
    out: Queue[Any],
) -> None:
    """Add *name* as a viewer through the server's repository."""
    with patch.object(file_user_repository, "update_users_file", _patched(read, other_read, wait_s, noop_lock)):
        FileUserRepository(path).update(lambda users: {**users, name: {"hash": "h", "role": "viewer"}})
    out.put((name, 0, ""))


def cli(
    path: Path,
    argv: list[str],
    read: Event,
    other_read: Event,
    wait_s: float,
    noop_lock: bool,  # noqa: FBT001
    out: Queue[Any],
) -> None:
    """Run ``gw-usermgr`` in this process with *argv*; puts its exit status and what it printed to stderr."""
    err = io.StringIO()
    status = 0
    with (
        patch.object(usermgr, "update_users_file", _patched(read, other_read, wait_s, noop_lock)),
        contextlib.redirect_stderr(err),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        try:
            usermgr.main([str(path), *argv])
        except SystemExit as exc:
            status = exc.code if isinstance(exc.code, int) else 1
    out.put((" ".join(argv), status, err.getvalue()))


def _people(path: Path) -> PeopleService:
    return PeopleService(FileUserRepository(path), PendingCodesStore(pending_codes_path(path)), pwd_context)


def people_add(
    path: Path,
    name: str,
    read: Event,
    other_read: Event,
    wait_s: float,
    noop_lock: bool,  # noqa: FBT001
    out: Queue[Any],
) -> None:
    """Add *name* as a viewer with a code, as an owner does on the Users page."""
    with patch.object(file_user_repository, "update_users_file", _patched(read, other_read, wait_s, noop_lock)):
        asyncio.run(_people(path).add(name, name, "viewer"))
    out.put((name, 0, ""))


def people_remove(
    path: Path,
    name: str,
    read: Event,
    other_read: Event,
    wait_s: float,
    noop_lock: bool,  # noqa: FBT001
    out: Queue[Any],
) -> None:
    """Remove *name* as an owner does on the Users page, naming the version read before the race."""
    service = _people(path)
    version = next(row["version"] for row in service.people() if row["username"] == name)
    status, err = 0, ""
    with patch.object(file_user_repository, "update_users_file", _patched(read, other_read, wait_s, noop_lock)):
        try:
            asyncio.run(service.remove(name, version, SessionStore()))
        except LastOwnerError as exc:
            status, err = 1, str(exc)
    out.put((name, status, err))
