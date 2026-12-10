# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The first owner of a gateway, and owner recovery, through a one-time setup code.

The gateway creates no user of its own: a password every gateway shares is
public the day the code is. A code exists only once the person with the box
runs ``gw-setup-code new`` on it (``nodescale-gateway setup-code`` on the
host), which prints it; they claim the gateway with it, naming the owner's
username and password. The code works once, and lasts until it is used or
replaced. No code is ever written to a log: logs are kept, collected and
shared, and a code in one would claim the gateway for whoever read it. While
no owner exists, the start logs only how to get one.

With an owner already present the command's code is a recovery code:
claiming with it makes the named user an owner with the new password
(creating them if needed), keeps every other user, and ends every session.

Only the code's hash is stored. Wrong codes are limited per client address
(the limiter the caller passes: five a minute, then even the right code is
refused until the minute has passed), so 60 bits cannot be walked through the
API, and one address that guesses never stops another from claiming.
"""

from __future__ import annotations

import asyncio
import re
import secrets
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, Protocol

from src.core.auth.roles import Role, role_of

if TYPE_CHECKING:
    from collections.abc import Callable

# No 0/O, 1/I/L: a code is read off a terminal and typed by hand.
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_LENGTH = 12  # 12 symbols of 31: about 59 bits
MIN_PASSWORD_LENGTH = 8
USERNAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,63}$")


class CodePurpose(str, Enum):
    FIRST_OWNER = "first-owner"
    RECOVERY = "recovery"


def new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))


def display_code(code: str) -> str:
    """``ABCDEFGHJKMN`` as ``ABCD-EFGH-JKMN``, the way the log prints it."""
    return "-".join(code[i : i + 4] for i in range(0, len(code), 4))


def normalize_code(text: str) -> str:
    """What a person typed, as a stored code reads: upper case, no dashes or spaces."""
    return re.sub(r"[\s-]", "", text).upper()


class SetupCodePort(Protocol):
    def issue(self, purpose: CodePurpose) -> str: ...

    def purpose(self) -> CodePurpose | None: ...

    def matches(self, code: str) -> CodePurpose | None: ...

    def clear(self) -> None: ...


class WrongCodesPort(Protocol):
    """Wrong codes counted per client address (``one_time_codes.WrongCodeLimiter``)."""

    def blocked(self, address: str) -> bool: ...

    def wrong(self, address: str) -> None: ...


class UsersPort(Protocol):
    def load(self) -> dict[str, Any]: ...

    def update(self, change: Callable[[dict[str, Any]], dict[str, Any]]) -> dict[str, Any]: ...


class SetupError(Exception):
    """A claim refused; ``status`` is the HTTP status the route answers with."""

    status = 400


class AlreadyClaimedError(SetupError):
    status = 409

    def __init__(self) -> None:
        super().__init__(
            "This gateway already has an owner. Ask an owner, or get a recovery code on the gateway itself."
        )


class WrongCodeError(SetupError):
    status = 401

    def __init__(self) -> None:
        super().__init__("Check the code and try again.")


class TooManyCodesError(SetupError):
    status = 429

    def __init__(self) -> None:
        super().__init__("Too many wrong setup codes. Wait a minute and try again.")


class InvalidOwnerError(SetupError):
    status = 422


@dataclass(frozen=True)
class Claim:
    username: str
    recovered: bool


class FirstOwnerSetup:
    def __init__(
        self,
        users: UsersPort,
        codes: SetupCodePort,
        hash_password: Callable[[str], str],
        wrong_codes: WrongCodesPort,
    ) -> None:
        self._users = users
        self._codes = codes
        self._hash = hash_password
        self._wrong_codes = wrong_codes

    def claimed(self) -> bool:
        """Whether any user is an owner."""
        return any(role_of(record) is Role.OWNER for record in self._users.load().values())

    def recovery_pending(self) -> bool:
        return self.claimed() and self._codes.purpose() is CodePurpose.RECOVERY

    def on_start(self) -> bool:
        """At start: whether the gateway still waits for its first owner.

        Nothing is issued: a code the command issued before the start keeps
        working. Once an owner exists a leftover first-owner code is deleted; a
        recovery code waits for its claim.
        """
        if self.claimed():
            if self._codes.purpose() is CodePurpose.FIRST_OWNER:
                self._codes.clear()
            return False
        return True

    def issue_code(self) -> tuple[CodePurpose, str]:
        """A new code, replacing any earlier one: a first-owner code while no
        owner exists, a recovery code once one does."""
        purpose = CodePurpose.RECOVERY if self.claimed() else CodePurpose.FIRST_OWNER
        return purpose, self._codes.issue(purpose)

    async def claim(self, code: str, username: str, password: str, address: str) -> Claim:
        """Make *username* an owner with *code*, claimed from client *address*.

        The code's Argon2 check, the new password's hash and the write under
        the users file's lock each run in a worker thread, so a claim never
        stalls the event loop that serves every other request. The wrong-code
        count is read and written here, on the event loop, never in a thread.
        """
        if self.claimed() and self._codes.purpose() is not CodePurpose.RECOVERY:
            raise AlreadyClaimedError()
        if self._wrong_codes.blocked(address):
            raise TooManyCodesError()
        purpose = await asyncio.to_thread(self._codes.matches, normalize_code(code))
        if purpose is None:
            self._wrong_codes.wrong(address)
            raise WrongCodeError()
        _check_owner(username, password)
        recovered = await asyncio.to_thread(self._make_owner, username, password, purpose)
        return Claim(username=username, recovered=recovered)

    def _make_owner(self, username: str, password: str, purpose: CodePurpose) -> bool:
        """Write *username* as an owner with *password*; whether the gateway had an owner already."""
        password_hash = self._hash(password)  # slow on purpose, so made before the users file is locked
        recovered: list[bool] = []

        def make_owner(users: dict[str, Any]) -> dict[str, Any]:
            # Decided on the users as the file holds them under its lock: an
            # owner made by anyone since the check above is seen here. A file
            # that cannot be read refuses before this runs, so it never reads
            # as "no owner yet", and the code is kept.
            has_owner = any(role_of(record) is Role.OWNER for record in users.values())
            if has_owner and purpose is not CodePurpose.RECOVERY:
                raise AlreadyClaimedError()
            # The code is spent before the owner is written: should the save
            # fail, the gateway issues a new code at its next start, and this
            # one never works twice.
            self._codes.clear()
            recovered.append(has_owner)
            # Whoever holds the gateway's console is in doubt, so every agent key
            # stops with every session: each person makes a new one.
            keyless = {
                name: {k: v for k, v in record.items() if k != "agent_keys"} if isinstance(record, dict) else record
                for name, record in users.items()
            }
            return {
                **keyless,
                username: {**keyless.get(username, {}), "hash": password_hash, "role": Role.OWNER.value},
            }

        self._users.update(make_owner)
        return recovered[0]


def _check_owner(username: str, password: str) -> None:
    if not USERNAME.fullmatch(username):
        raise InvalidOwnerError(
            "A username is 1 to 64 letters, digits, dots, dashes, underscores or @, starting with a letter or digit."
        )
    if len(password) < MIN_PASSWORD_LENGTH:
        raise InvalidOwnerError(f"A password has at least {MIN_PASSWORD_LENGTH} characters.")
