# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Adapter wrapping the file-backed user store as UserRepositoryPort."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from src.core.auth.user_changes import UsersChange, UsersUnreadableError
from src.infrastructure.auth.auth_rules import (
    load_users_from_file,
    update_users_file,
    with_role,
)

log = logging.getLogger(__name__)

# What identifies one version of the file: a save renames a new file into
# place, so the inode moves even when the size and modification time do not.
_Stamp = tuple[int, int, int]


def _stamp(path: Path) -> _Stamp | None:
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    return (st.st_mtime_ns, st.st_size, st.st_ino)


class FileUserRepository:
    """Implements UserRepositoryPort via the existing JSON file functions.

    The users-file path is captured at construction time so the port surface
    stays storage-agnostic — callers depend on ``UserRepositoryPort`` and
    never need to know where the file lives. The composition root resolves
    the path from settings and injects it once.

    Reads are checked against the file's stamp (modification time, size and
    inode), one ``stat`` per read, and parsed again only when it moved. So the
    server sees a user that ``gw-usermgr`` added, changed or removed on the
    next read, without a restart, and a request costs one ``stat`` however many
    users there are. Every record read carries its ``role``.

    Writes go through ``update``, which applies a change to the file as it is
    under the users file's lock; there is no way to save a copy read earlier.
    """

    def __init__(self, users_file: Path | str) -> None:
        self._users_file = Path(users_file)
        self._stamp: _Stamp | None = None
        self._users: dict[str, Any] = {}
        self._read_once = False

    def load(self) -> dict[str, Any]:
        stamp = _stamp(self._users_file)
        if stamp is None:
            self._stamp, self._users, self._read_once = None, {}, True
        elif stamp != self._stamp:
            try:
                raw = load_users_from_file(self._users_file)
            except UsersUnreadableError as exc:
                # A hand edit can leave the file unreadable. Keep serving the
                # last good copy rather than signing everyone out, and read the
                # file again on the next call. With no good copy yet there is
                # nothing to keep: refuse, rather than read the file as "no
                # users", which would also read as "no owner yet".
                if not self._read_once:
                    raise
                log.warning("Users file %s could not be read (%s); keeping the last copy", self._users_file, exc)
                return self._users
            self._users = {name: with_role(record) for name, record in raw.items()}
            self._stamp, self._read_once = stamp, True
        return self._users

    def get(self, username: str) -> dict[str, Any] | None:
        """The current record of *username*, with its role, or ``None`` when there is none."""
        record = self.load().get(username)
        return dict(record) if record is not None else None

    def update(self, change: UsersChange) -> dict[str, Any]:
        """Apply *change* to the users the file holds now, under its lock, and save; returns the users saved.

        Raises ``LastOwnerError`` for a change that leaves no owner, and
        ``UsersUnreadableError`` when the file does not hold users; neither writes.
        """
        users = update_users_file(self._users_file, change)
        self._stamp = None
        return users
