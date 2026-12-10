# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The people who can sign in to a gateway, as an owner manages them.

Each person is a record in the users file. What the Users page shows of one is
built here: their name and role, whether they hold a password or a pending
code, their agent key's state, and the record's ``version``. Every write an
owner makes names the version they saw, and is refused when the record has
changed since, so two owners never overwrite each other blind.

The version covers what an owner sees and acts on: the role, the name, the
agent key, whether a password is set and the pending code. It leaves out the
password hash itself (a person changing their own password is no conflict) and
the key's last use (written by the key's own use, at most once an hour).
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any

from src.core.auth.first_owner import MIN_PASSWORD_LENGTH, USERNAME
from src.core.auth.roles import Role, parse_role, role_of

DISPLAY_NAME_MAX = 80
# An agent key stops after this long without an exchange; its record stays, so the page can say so.
KEY_UNUSED_LIMIT = timedelta(days=90)


class PeopleError(Exception):
    """A people change refused: the status, title and words the answer carries."""

    status = 400
    title = "Not changed"
    problem = "people-refused"

    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


class NoSuchPersonError(PeopleError):
    status = 404
    title = "No such person"
    problem = "person-not-found"

    def __init__(self, username: str) -> None:
        super().__init__(f"No one signs in to this gateway as {username}.")


class PersonExistsError(PeopleError):
    status = 409
    title = "Username taken"
    problem = "person-exists"

    def __init__(self, username: str) -> None:
        super().__init__(f"{username} can already sign in to this gateway. Choose another username.")


class InvalidPersonError(PeopleError):
    title = "Not a valid person"
    problem = "person-invalid"


class StaleVersionError(PeopleError):
    status = 409
    title = "Changed just now"
    problem = "person-changed"

    def __init__(self, name: str) -> None:
        super().__init__(f"Someone else changed {name} just now. The list is updated; try again.")


class OwnResetError(PeopleError):
    status = 409
    title = "Not for your own account"
    problem = "own-reset"

    def __init__(self) -> None:
        super().__init__("Change your own password from the account menu.")


class CodeNotRightError(PeopleError):
    """A wrong, spent, replaced or expired code: one answer for all, so none can be told apart."""

    status = 401
    title = "That code is not right"
    problem = "code-not-right"

    def __init__(self) -> None:
        super().__init__("Check it with the owner who gave it to you. A code works once and stops after 7 days.")


class TooManyWrongCodesError(PeopleError):
    status = 429
    title = "Too many wrong codes"
    problem = "too-many-codes"

    def __init__(self) -> None:
        super().__init__("Wait a minute and try again.")


class WrongCurrentPasswordError(PeopleError):
    title = "Wrong current password"
    problem = "wrong-current-password"

    def __init__(self) -> None:
        super().__init__("That is not your current password.")


class PasswordSessionOnlyError(PeopleError):
    """A password is changed from a password session; an agent key or a cloud session never changes one."""

    status = 403
    title = "Sign in with your password"
    problem = "password-session-only"

    def __init__(self) -> None:
        super().__init__("Sign in with your password to change it.")


class PasswordRuleError(PeopleError):
    title = "Password not accepted"
    problem = "password-rule"


def check_username(username: str) -> str:
    if not USERNAME.fullmatch(username):
        raise InvalidPersonError(
            "A username is up to 64 letters, digits, dots, dashes, underscores and @, starting with a letter or digit."
        )
    return username


def check_display_name(name: str) -> str:
    name = " ".join(name.split())
    if not name:
        raise InvalidPersonError("Give the person's name.")
    if len(name) > DISPLAY_NAME_MAX:
        raise InvalidPersonError(f"A name is at most {DISPLAY_NAME_MAX} characters.")
    return name


def check_role(value: str) -> Role:
    role = parse_role(value)
    if role is None:
        raise InvalidPersonError("A role is viewer, operator or owner.")
    return role


def check_new_password(password: str, confirm: str | None = None) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise PasswordRuleError(f"A password needs at least {MIN_PASSWORD_LENGTH} characters.")
    if confirm is not None and confirm != password:
        raise PasswordRuleError("The two passwords are not the same.")
    return password


def name_of(username: str, record: dict[str, Any]) -> str:
    """The person as people know them: their name, or their username when they have none."""
    name = record.get("display_name")
    return name if isinstance(name, str) and name else username


def _when(text: object) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def agent_key_summary(record: dict[str, Any], now: datetime) -> dict[str, Any] | None:
    """The person's agent key as the Users page shows it, or ``None`` when they have none.

    ``state`` is ``active``, ``expired`` (past its expiry) or ``unused`` (no
    exchange for 90 days); a stopped key's record stays so the page can say
    why. A key acts at the lowest of the person's role now, its cap and
    operator.
    """
    keys = record.get("agent_keys")
    if not isinstance(keys, list) or not keys or not isinstance(keys[0], dict):
        return None
    key = keys[0]
    cap = parse_role(key.get("cap")) or Role.VIEWER
    expires = _when(key.get("expires_at"))
    last = _when(key.get("last_used")) or _when(key.get("created_at"))
    if expires is None or now >= expires:
        state = "expired"
    elif last is None or now - last >= KEY_UNUSED_LIMIT:
        state = "unused"
    else:
        state = "active"
    acting = min((role_of(record), cap, Role.OPERATOR), key=lambda role: role.rank)
    return {
        "state": state,
        "cap": cap.value,
        "acting_role": acting.value,
        "created_at": key.get("created_at"),
        "expires_at": key.get("expires_at"),
        "last_used": key.get("last_used"),
    }


def version_of(record: dict[str, Any], pending: dict[str, Any] | None) -> str:
    """A short hash of what an owner sees of *record* and its pending code."""
    seen = {k: v for k, v in record.items() if k not in ("hash", "agent_keys")}
    keys = record.get("agent_keys")
    if isinstance(keys, list):
        seen["agent_keys"] = [
            {k: v for k, v in key.items() if k != "last_used"} if isinstance(key, dict) else key for key in keys
        ]
    seen["password_set"] = bool(record.get("hash"))
    seen["pending_code"] = None if pending is None else [pending.get("purpose"), pending.get("issued_at")]
    text = json.dumps(seen, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def person_view(username: str, record: dict[str, Any], pending: dict[str, Any] | None, now: datetime) -> dict[str, Any]:
    """One row of the Users page."""
    return {
        "username": username,
        "display_name": name_of(username, record),
        "role": role_of(record).value,
        "password_set": bool(record.get("hash")),
        "pending_code": None
        if pending is None
        else {"purpose": pending.get("purpose"), "expires_at": pending.get("expires_at")},
        "agent_key": agent_key_summary(record, now),
        "version": version_of(record, pending),
    }
