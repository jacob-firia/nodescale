# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A person's agent key: the rules, with no I/O.

Each person may hold one agent key. It is a token the gateway signs with its own
agent key (``kind`` ``agent-key``, ``sub`` the username, no role) and shows once;
the users file keeps only its record on the account, ``agent_keys``: a list of at
most one ``{jti, kid, created_at, expires_at, cap, last_used}``.

The key never carries a role. Every exchange, and every request on the session
an exchange opens, reads the account again and acts at the lowest of the
person's role now, the key's cap and operator. So a demotion counts from the
agent's next request, and a removal, a rotate or a turn-off stops it there.

A key lasts a year. It stops after 90 days with no exchange; ``last_used`` is
kept to the hour and written at most once an hour. A stopped or expired record
stays on the account, so the console can say why, until a new key replaces it.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from src.core.auth.people import KEY_UNUSED_LIMIT, PeopleError, name_of
from src.core.auth.roles import Role, parse_role, role_of

#: How long a key lasts from when it is made.
KEY_LIFETIME = timedelta(days=365)

#: The longest a session exchanged from a key lasts; the agent's host exchanges again after it.
SESSION_LIMIT = timedelta(hours=24)

#: The roles a key may be capped at. Never owner: an agent never manages people or keys.
KEY_CAPS = (Role.VIEWER, Role.OPERATOR)

#: The auth source an agent-key session records, so every audit line names the lane.
AUTH_SOURCE_AGENT_KEY = "agent-key"

#: How much of the gateway's and the owner's names a refusal keeps.
GATEWAY_NAME_MAX = 24
OWNER_NAME_MAX = 19

#: Why a key was refused: ``stopped`` (no account, or the account holds no such key),
#: ``expired`` (past its year, or unused 90 days), ``old`` (a token from before per-person keys).
RefusalReason = Literal["stopped", "expired", "old"]

_REFUSALS: dict[str, str] = {
    "stopped": "Agent key for {G} stopped. Ask {O} or make a new one on Connect an Agent.",
    "expired": "Agent key for {G} expired. Make a new one on Connect an Agent or ask {O}.",
    "old": "Old agent token. Make a key on Connect an Agent at {G} or ask {O}.",
}


class CapTooHighError(PeopleError):
    """A key capped above the person's role, or above operator."""

    title = "Not an allowed role"
    problem = "agent-key-cap"

    def __init__(self, cap: str, role: Role) -> None:
        most = min((role, Role.OPERATOR), key=lambda r: r.rank)
        super().__init__(f"A key may act as at most {most.value}; {cap!r} is not allowed for a {role.value}.")


class NoLiveKeyError(PeopleError):
    """Rotate or turn off naming a key that is not the person's current one (a stale tab), or no key at all."""

    status = 409
    title = "Changed just now"
    problem = "agent-key-changed"

    def __init__(self) -> None:
        super().__init__("Your agent key has changed since this page loaded. Reload it.")


class KeyExistsError(PeopleError):
    """Make a key while a live one exists; rotate or turn it off first."""

    status = 409
    title = "You have a key"
    problem = "agent-key-exists"

    def __init__(self) -> None:
        super().__init__("You already have a working agent key. Rotate or turn it off first.")


class NoKeyError(PeopleError):
    """An owner turns off the key of someone who has none."""

    status = 409
    title = "No agent key"
    problem = "agent-key-none"

    def __init__(self, name: str) -> None:
        super().__init__(f"{name} has no agent key.")


class ConsoleOnlyError(PeopleError):
    """A key made, rotated or turned off by anything but a password session: an agent never manages keys."""

    status = 403
    title = "Sign in with your password"
    problem = "agent-key-console-only"

    def __init__(self) -> None:
        super().__init__("Sign in to the console with your password to make or change your agent key.")


class AgentKeyRefused(Exception):  # noqa: N818 -- a refusal, read by the handler that words it
    """A key the exchange or a request on its session refuses, and why."""

    def __init__(self, reason: RefusalReason) -> None:
        self.reason: RefusalReason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class CheckedKey:
    """A key that passed: the account's record, the key's record and the role it acts at now."""

    record: dict[str, Any]
    key: dict[str, Any]
    acting: Role


def acting_role(role: Role, cap: Role) -> Role:
    """The lowest of the person's role, the key's cap and operator."""
    return min((role, cap, Role.OPERATOR), key=lambda r: r.rank)


def check_cap(role: Role, cap: str) -> Role:
    """The cap asked for, when it is viewer or operator and no higher than *role*.

    Raises:
        CapTooHighError: Anything else.
    """
    asked = parse_role(cap)
    if asked is None or asked not in KEY_CAPS or asked.rank > role.rank:
        raise CapTooHighError(cap, role)
    return asked


def _when(text: object) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return None
    return when if when.tzinfo is not None else when.replace(tzinfo=UTC)


def last_used_stamp(now: datetime) -> str:
    """*now* rounded down to the hour, as the record keeps it."""
    return now.astimezone(UTC).replace(minute=0, second=0, microsecond=0).isoformat()


def should_write_last_used(key: dict[str, Any], now: datetime) -> bool:
    """Whether the hour has turned since the key's recorded last use."""
    return key.get("last_used") != last_used_stamp(now)


def new_key_record(jti: str, kid: str, cap: Role, now: datetime) -> dict[str, Any]:
    """The record of a key made at *now*, never yet used."""
    return {
        "jti": jti,
        "kid": kid,
        "created_at": now.isoformat(),
        "expires_at": (now + KEY_LIFETIME).isoformat(),
        "cap": cap.value,
        "last_used": None,
    }


def current_key(record: dict[str, Any] | None) -> dict[str, Any] | None:
    """The account's key record, or ``None`` when it holds none."""
    keys = record.get("agent_keys") if isinstance(record, dict) else None
    if not isinstance(keys, list) or not keys or not isinstance(keys[0], dict):
        return None
    return keys[0]


def is_live(key: dict[str, Any], now: datetime) -> bool:
    """Unexpired and used (or made) within 90 days."""
    expires = _when(key.get("expires_at"))
    last = _when(key.get("last_used")) or _when(key.get("created_at"))
    return expires is not None and now < expires and last is not None and now - last < KEY_UNUSED_LIMIT


def check_key(users: dict[str, Any], username: str, jti: str, now: datetime, kid: str | None = None) -> CheckedKey:
    """The account's live key *jti*, and the role it acts at now.

    Raises:
        AgentKeyRefused: ``stopped`` when the account is gone or holds no such key
            (or the key was signed under another gateway key than the one recorded);
            ``expired`` when the key is past its year or unused 90 days.
    """
    record = users.get(username)
    key = current_key(record)
    if record is None or key is None or key.get("jti") != jti:
        raise AgentKeyRefused("stopped")
    if kid is not None and key.get("kid") != kid:
        raise AgentKeyRefused("stopped")
    if not is_live(key, now):
        raise AgentKeyRefused("expired")
    cap = parse_role(key.get("cap"))
    if cap is None or cap not in KEY_CAPS:
        raise AgentKeyRefused("stopped")
    return CheckedKey(record=record, key=key, acting=acting_role(role_of(record), cap))


def session_expiry(key_expires: datetime, now: datetime) -> datetime:
    """When a session exchanged at *now* ends: a day on, or the key's expiry if sooner."""
    return min(key_expires, now + SESSION_LIMIT)


def key_expiry(key: dict[str, Any]) -> datetime:
    """The key record's expiry (a record with none reads as already expired)."""
    return _when(key.get("expires_at")) or datetime.min.replace(tzinfo=UTC)


def _ascii(text: str) -> str:
    """*text* in ASCII: accents dropped, anything else left out (the agent's host drops non-ASCII headers)."""
    flat = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return "".join(ch for ch in flat if ch.isprintable())


def cut(text: str, limit: int) -> str:
    """*text*, or its first ``limit - 3`` characters and ``...`` when longer than *limit*."""
    return text if len(text) <= limit else text[: limit - 3] + "..."


def first_owner_name(users: dict[str, Any]) -> str:
    """The first owner by username, as people know them; ``an owner`` when the file holds none."""
    owners = sorted(
        name for name, record in users.items() if isinstance(record, dict) and role_of(record) is Role.OWNER
    )
    return name_of(owners[0], users[owners[0]]) if owners else "an owner"


def refusal_text(reason: str, gateway: str, owner: str) -> str:
    """What the agent is told, at most 110 ASCII characters, naming the gateway and an owner."""
    return (
        _REFUSALS[reason]
        .replace("{G}", cut(_ascii(gateway).strip() or "this gateway", GATEWAY_NAME_MAX))
        .replace("{O}", cut(_ascii(owner).strip() or "an owner", OWNER_NAME_MAX))
    )
