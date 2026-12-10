# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Authentication utility functions: the users file and its records.

A user record is ``{"hash": ..., "role": ..., "is_admin": ...}``. Records
written before roles existed carry only ``is_admin``; ``with_role`` reads them
through ``role_of`` (owner when true, operator when false). Saving writes both
fields, ``is_admin`` true only for an owner, so an image that predates roles
still reads the file the same way.

The gateway server and ``gw-usermgr`` both write the file. Every write goes
through ``update_users_file``: it locks the file's folder, reads the file,
applies one change and saves, so two writers never each save a copy the other
has since changed. A save writes a temporary file beside the old one and
renames it over it: a reader sees the old file or the new one, never half of
one. A file that does not hold users is never written over. Never load, edit
and save the file outside ``update_users_file``: that write loses a concurrent
one. ``tests/integration/auth/test_users_file_race.py`` races two writers held
between their read and their write, and checks that without the lock the race
really loses a change.
"""

import contextlib
import fcntl
import json
import os
import stat
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from passlib.context import CryptContext

from src.core.auth.roles import Role, role_of
from src.core.auth.user_changes import UsersChange, UsersUnreadableError, check_an_owner_remains

# Use single-threaded argon2 for compatibility across all environments
pwd_context = CryptContext(schemes=["argon2"], deprecated="auto", argon2__parallelism=1)


def load_users_from_file(users_file: Path) -> dict[str, Any]:
    """The users the file holds, by username; no users when there is no file.

    Raises ``UsersUnreadableError`` when the file exists but cannot be read or
    does not hold an object of user records: an empty or half-edited file is
    never read as "no users".
    """
    try:
        text = users_file.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as exc:
        raise UsersUnreadableError(str(users_file), str(exc)) from exc
    try:
        users = json.loads(text)
    except json.JSONDecodeError as exc:
        raise UsersUnreadableError(str(users_file), f"not JSON: {exc}") from exc
    if not isinstance(users, dict):
        raise UsersUnreadableError(str(users_file), "it does not hold an object of users")
    for name, record in users.items():
        if not isinstance(record, dict):
            raise UsersUnreadableError(str(users_file), f"the record of {name!r} is not an object")
    return users


def with_role(record: dict[str, Any]) -> dict[str, Any]:
    """*record* with its ``role`` and the matching ``is_admin``, a legacy record's role read from ``is_admin``."""
    role = role_of(record)
    return {**record, "role": role.value, "is_admin": role is Role.OWNER}


def _keep_access(users_file: Path, temp: Path) -> None:
    """Give the replacement the old file's mode and owner, so whoever could read it still can.

    A rename installs a new file owned by its writer: an owner running the
    command line as root would otherwise leave a file the server cannot read.
    A new file is readable by its owner only, since it holds password hashes.
    """
    try:
        current = users_file.stat()
    except FileNotFoundError:
        temp.chmod(0o600)
        return
    temp.chmod(stat.S_IMODE(current.st_mode))
    if hasattr(os, "chown"):
        with contextlib.suppress(PermissionError):
            os.chown(temp, current.st_uid, current.st_gid)


def save_users_to_file(users_file: Path, users: dict[str, Any]) -> None:
    """Write *users* to the file, every record with its role, replacing the file in one rename.

    This only writes. A writer changes users with ``update_users_file``, which
    calls it with the lock held; calling it with a copy read earlier would
    undo whatever another writer saved since.
    """
    stored = {name: with_role(record) for name, record in users.items()}
    users_file.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=users_file.parent, prefix=f".{users_file.name}.", suffix=".tmp")
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(stored, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        _keep_access(users_file, temp)
        temp.replace(users_file)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


@contextlib.contextmanager
def users_file_lock(users_file: Path) -> Iterator[None]:
    """Hold the users file's lock: an exclusive ``flock`` on the folder that holds it.

    The folder is locked rather than the file because a save renames a new
    file over the old one, and a lock on the old file would not stop a writer
    that opened the new one. Locking the folder, opened read-only, creates no
    file, so the server and ``gw-usermgr`` run as root share it whatever user
    each runs as. The lock is released when the folder is closed, also when
    the process dies.
    """
    users_file.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(users_file.parent, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def update_users_file(
    users_file: Path,
    change: UsersChange,
    *,
    lock: Callable[[Path], contextlib.AbstractContextManager[None]] | None = None,
    between: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Apply *change* to the users the file holds now, under the lock, and save the result.

    *change* gets every record with its role and returns the users to save; it
    may raise to refuse, and then nothing is written. A change that leaves a
    gateway with an owner without one raises ``LastOwnerError``, and a file
    that does not hold users raises ``UsersUnreadableError``; neither writes.
    Returns the users saved.

    *lock* and *between* are for tests only: *between* is called with the
    users read, before the change is applied, so a test can make two writers
    meet there; *lock* replaces ``users_file_lock``, so a test can show that a
    write is lost without it.
    """
    with (lock or users_file_lock)(users_file):
        before = {name: with_role(record) for name, record in load_users_from_file(users_file).items()}
        if between is not None:
            between({name: dict(record) for name, record in before.items()})
        after = change({name: dict(record) for name, record in before.items()})
        check_an_owner_remains(before, after)
        save_users_to_file(users_file, after)
        return {name: with_role(record) for name, record in after.items()}
