# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What an owner does to the people who sign in, and what a person does with a code or their own password.

Every write is one locked change of the users file (``UserRepositoryPort.update``):
the pending codes it issues, spends or withdraws are written inside that same
change, so a code and the record it belongs to never disagree, and the last-owner
rule is checked against the users as they are. Each change runs in a worker
thread: it waits for the users file's lock, and a code or password change also
does Argon2 work, which takes a tenth of a second or more on a small gateway.
The wrong-code count and the session store are read and written on the event
loop, never in the thread. Sessions are ended after the write:

- removing a person ends every session they hold;
- a reset clears their password and ends their password sessions; their agent
  key keeps working;
- spending a code ends their older password sessions and signs them in;
- changing your own password ends your other password sessions and keeps this one.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from src.core.auth import one_time_codes as codes_rules
from src.core.auth.first_owner import display_code
from src.core.auth.one_time_codes import CodePurpose, WrongCodeLimiter
from src.core.auth.people import (
    CodeNotRightError,
    NoSuchPersonError,
    OwnResetError,
    PersonExistsError,
    StaleVersionError,
    TooManyWrongCodesError,
    WrongCurrentPasswordError,
    check_display_name,
    check_new_password,
    check_role,
    check_username,
    name_of,
    person_view,
    version_of,
)
from src.core.auth.user_changes import check_an_owner_remains
from src.core.shared import clock

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.auth.ports import PasswordHasherPort, PendingCodesPort, SessionStorePort, UserRepositoryPort
    from src.core.auth.user_changes import UsersChange


def _password_sessions_of(username: str) -> Callable[[dict[str, Any]], bool]:
    """Matches the password sessions of *username* (an agent key's sessions are not password sessions)."""
    return lambda user: user.get("username") == username and user.get("auth_source") == "session"


def _every_session_of(username: str) -> Callable[[dict[str, Any]], bool]:
    return lambda user: user.get("username") == username


class PeopleService:
    """The Users page's operations, the welcome code and the password change, over the users file."""

    def __init__(
        self,
        repository: UserRepositoryPort,
        codes: PendingCodesPort,
        hasher: PasswordHasherPort,
        limiter: WrongCodeLimiter | None = None,
    ) -> None:
        self._repository = repository
        self._codes = codes
        self._hasher = hasher
        # One per server, so the wrong-code count is the server's; never the setup claim's.
        self._limiter = limiter or WrongCodeLimiter()

    # -- reads -----------------------------------------------------------------------------------

    def people(self) -> list[dict[str, Any]]:
        """Every person who can sign in, in file order, as the Users page lists them."""
        now = clock.now()
        pending = codes_rules.live_codes(self._codes.read(), now)
        return [person_view(name, record, pending.get(name), now) for name, record in self._repository.load().items()]

    # -- owner writes ----------------------------------------------------------------------------

    async def add(self, username: str, display_name: str, role: str) -> tuple[dict[str, Any], str, str]:
        """Add a person with no password and an invite code; their row, the code to show once, its expiry."""
        username = check_username(username)
        name = check_display_name(display_name)
        given = check_role(role)
        issued: list[tuple[str, dict[str, Any]]] = []

        def change(users: dict[str, Any]) -> dict[str, Any]:
            if username in users:
                raise PersonExistsError(username)
            issued.append(self._issue(username, CodePurpose.INVITE))
            users[username] = {"role": given.value, "display_name": name}
            return users

        saved = await self._update(change)
        return self._issued(username, saved[username], *issued[0])

    async def change(
        self, username: str, version: str, *, role: str | None = None, display_name: str | None = None
    ) -> dict[str, Any]:
        """Change a person's role or name; the last-owner rule applies to the caller's own row as to anyone's."""
        new_role = None if role is None else check_role(role)
        new_name = None if display_name is None else check_display_name(display_name)

        def change(users: dict[str, Any]) -> dict[str, Any]:
            record = self._current(users, username, version)
            if new_role is not None:
                record["role"] = new_role.value
            if new_name is not None:
                record["display_name"] = new_name
            users[username] = record
            return users

        saved = await self._update(change)
        return self._view(username, saved[username])

    async def remove(self, username: str, version: str, sessions: SessionStorePort) -> int:
        """Remove a person, withdraw their code and end every session they hold; how many ended."""

        def change(users: dict[str, Any]) -> dict[str, Any]:
            self._current(users, username, version)
            after = {name: record for name, record in users.items() if name != username}
            # Checked here too, before the pending codes are touched: a refused removal changes nothing.
            check_an_owner_remains(users, after)
            self._codes.write(codes_rules.withdraw(self._codes.read(), username, clock.now()))
            return after

        await self._update(change)
        return sessions.delete_sessions(_every_session_of(username))

    async def reset(
        self, username: str, version: str, by: str, sessions: SessionStorePort
    ) -> tuple[dict[str, Any], str, str]:
        """Clear a person's password, end their password sessions and give them a reset code.

        An owner resets someone else; their own password is changed from the
        account menu, which asks for the current one.
        """
        if username == by:
            raise OwnResetError
        issued: list[tuple[str, dict[str, Any]]] = []

        def change(users: dict[str, Any]) -> dict[str, Any]:
            record = self._current(users, username, version)
            record.pop("hash", None)
            users[username] = record
            issued.append(self._issue(username, CodePurpose.RESET))
            return users

        saved = await self._update(change)
        sessions.delete_sessions(_password_sessions_of(username))
        return self._issued(username, saved[username], *issued[0])

    # -- a person's own writes -------------------------------------------------------------------

    async def welcome(self, code: str, password: str, confirm: str, address: str, sessions: SessionStorePort) -> str:
        """Set the password of the person whose code *code* is; their username.

        From an address that has sent ``MAX_WRONG_CODES`` wrong codes in the
        last minute even the right code is refused, so a code cannot be walked.
        The code is spent in the same locked change that sets the password.
        """
        if self._limiter.blocked(address):
            raise TooManyWrongCodesError
        check_new_password(password, confirm)
        found: list[str] = []

        def change(users: dict[str, Any]) -> dict[str, Any]:
            now = clock.now()
            pending = self._codes.read()
            username = codes_rules.holder(pending, code, now, self._hasher.verify)
            if username is None or username not in users:
                raise CodeNotRightError
            self._codes.write(codes_rules.withdraw(pending, username, now))
            users[username]["hash"] = self._hasher.hash(password)
            found.append(username)
            return users

        try:
            await self._update(change)
        except CodeNotRightError:
            self._limiter.wrong(address)
            raise
        sessions.delete_sessions(_password_sessions_of(found[0]))
        return found[0]

    async def change_password(
        self, username: str, current: str, new: str, sessions: SessionStorePort, keep: str | None
    ) -> int:
        """Change *username*'s own password; their other password sessions end, *keep* stays. How many ended."""
        check_new_password(new)

        def change(users: dict[str, Any]) -> dict[str, Any]:
            record = users.get(username)
            if record is None:
                raise NoSuchPersonError(username)
            stored = record.get("hash")
            try:
                ok = bool(stored) and self._hasher.verify(current, stored)
            except (ValueError, TypeError):
                ok = False
            if not ok:
                raise WrongCurrentPasswordError
            record["hash"] = self._hasher.hash(new)
            return users

        await self._update(change)
        return sessions.delete_sessions(_password_sessions_of(username), keep=keep)

    # -- helpers ---------------------------------------------------------------------------------

    async def _update(self, change: UsersChange) -> dict[str, Any]:
        """Apply *change* to the users file under its lock, in a worker thread; the users saved."""
        return await asyncio.to_thread(self._repository.update, change)

    def _current(self, users: dict[str, Any], username: str, version: str) -> dict[str, Any]:
        """*username*'s record as it is, when it is still the version the owner saw."""
        record = users.get(username)
        if record is None:
            raise NoSuchPersonError(username)
        pending = codes_rules.live_codes(self._codes.read(), clock.now()).get(username)
        if version != version_of(record, pending):
            raise StaleVersionError(name_of(username, record))
        return dict(record)

    def _issue(self, username: str, purpose: CodePurpose) -> tuple[str, dict[str, Any]]:
        """A new code for *username*, replacing theirs, written; the code and its entry. Only inside a change."""
        updated, code = codes_rules.issue(self._codes.read(), username, purpose, clock.now(), self._hasher.hash)
        self._codes.write(updated)
        return code, updated[username]

    def _view(self, username: str, record: dict[str, Any]) -> dict[str, Any]:
        now = clock.now()
        return person_view(username, record, codes_rules.live_codes(self._codes.read(), now).get(username), now)

    @staticmethod
    def _issued(
        username: str, record: dict[str, Any], code: str, entry: dict[str, Any]
    ) -> tuple[dict[str, Any], str, str]:
        """The person's row, the code as the log shows it, and when it stops."""
        return person_view(username, record, entry, clock.now()), display_code(code), entry["expires_at"]
