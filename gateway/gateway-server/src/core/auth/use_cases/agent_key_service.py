# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A person's agent key: make, rotate, turn off, and the check every agent request runs.

Every write is one locked change of the users file (``UserRepositoryPort.update``),
decided on the account as it is under the lock, so a rotate swaps the key in one
write: there is no moment with two working keys, or none. Each change runs in a
worker thread, since it waits for the users file's lock and saves the file with
an fsync; the session store is read and written on the event loop. The sessions
a stopped key opened are ended after the write; until then, each of their
requests reads the account again and is refused, so the order costs nothing.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from src.core.auth.agent_keys import (
    CheckedKey,
    KeyExistsError,
    NoKeyError,
    NoLiveKeyError,
    acting_role,
    check_cap,
    check_key,
    current_key,
    first_owner_name,
    is_live,
    last_used_stamp,
    new_key_record,
    refusal_text,
    should_write_last_used,
)
from src.core.auth.people import NoSuchPersonError, agent_key_summary, name_of
from src.core.auth.roles import Role, parse_role, role_of
from src.core.shared import clock

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from src.core.auth.agent_tokens import NewAgentKey
    from src.core.auth.ports import SessionStorePort, UserRepositoryPort
    from src.core.auth.user_changes import UsersChange


def _sessions_of_key(jti: str) -> Callable[[dict[str, Any]], bool]:
    return lambda user: user.get("agent_key_jti") == jti


def key_view(record: dict[str, Any] | None, now: datetime) -> dict[str, Any] | None:
    """The person's key as their own page shows it: the Users page's summary and its ``jti``."""
    if record is None:
        return None
    summary = agent_key_summary(record, now)
    key = current_key(record)
    if summary is None or key is None:
        return None
    return {**summary, "jti": key.get("jti")}


class AgentKeyService:
    """The agent key operations, over the users file."""

    def __init__(self, repository: UserRepositoryPort) -> None:
        self._repository = repository

    # -- a person's own key ----------------------------------------------------------------------

    def mine(self, username: str) -> dict[str, Any] | None:
        """*username*'s key, or ``None``."""
        return key_view(self._repository.load().get(username), clock.now())

    async def create(self, username: str, cap: str, mint: Callable[[str], NewAgentKey]) -> tuple[dict[str, Any], str]:
        """Make *username* a key capped at *cap*, replacing a stopped or expired record; its view and the key.

        Raises:
            CapTooHighError: *cap* above the person's role, or above operator.
            KeyExistsError: The person already holds a working key.
        """
        made: list[NewAgentKey] = []

        def change(users: dict[str, Any]) -> dict[str, Any]:
            record = users.get(username)
            if record is None:
                raise NoSuchPersonError(username)
            capped = check_cap(role_of(record), cap)
            now = clock.now()
            key = current_key(record)
            if key is not None and is_live(key, now):
                raise KeyExistsError
            new = mint(username)
            made.append(new)
            users[username] = {**record, "agent_keys": [new_key_record(new.jti, new.kid, capped, new.created_at)]}
            return users

        saved = await self._update(change)
        return self._shown(saved[username]), made[0].token

    async def rotate(
        self, username: str, jti: str, mint: Callable[[str], NewAgentKey], sessions: SessionStorePort
    ) -> tuple[dict[str, Any], str]:
        """Swap *username*'s key *jti* for a new one at the same cap; the old key's sessions end.

        Raises:
            NoLiveKeyError: *jti* is not the person's current key (a stale page), or they hold none.
        """
        made: list[NewAgentKey] = []

        def change(users: dict[str, Any]) -> dict[str, Any]:
            record = users.get(username)
            key = current_key(record)
            if record is None or key is None or key.get("jti") != jti:
                raise NoLiveKeyError
            # A person demoted since the key was made gets a key capped at their role now, never
            # above it; refusing would only make them turn the key off and make a new one.
            role = role_of(record)
            capped = check_cap(role, acting_role(role, parse_role(key.get("cap")) or Role.VIEWER).value)
            new = mint(username)
            made.append(new)
            users[username] = {**record, "agent_keys": [new_key_record(new.jti, new.kid, capped, new.created_at)]}
            return users

        saved = await self._update(change)
        sessions.delete_sessions(_sessions_of_key(jti))
        return self._shown(saved[username]), made[0].token

    async def turn_off(self, username: str, jti: str, sessions: SessionStorePort) -> int:
        """Turn off *username*'s key *jti*; how many of its sessions ended.

        Raises:
            NoLiveKeyError: *jti* is not the person's current key, or they hold none.
        """

        def change(users: dict[str, Any]) -> dict[str, Any]:
            record = users.get(username)
            key = current_key(record)
            if record is None or key is None or key.get("jti") != jti:
                raise NoLiveKeyError
            users[username] = {k: v for k, v in record.items() if k != "agent_keys"}
            return users

        await self._update(change)
        return sessions.delete_sessions(_sessions_of_key(jti))

    # -- an owner's control ----------------------------------------------------------------------

    async def turn_off_for(self, username: str, sessions: SessionStorePort) -> int:
        """Turn off someone's key, whatever its state; how many of its sessions ended.

        Raises:
            NoSuchPersonError: No such person.
            NoKeyError: They hold no key.
        """
        ended: list[str] = []

        def change(users: dict[str, Any]) -> dict[str, Any]:
            record = users.get(username)
            if record is None:
                raise NoSuchPersonError(username)
            key = current_key(record)
            if key is None:
                raise NoKeyError(name_of(username, record))
            ended.append(str(key.get("jti")))
            users[username] = {k: v for k, v in record.items() if k != "agent_keys"}
            return users

        await self._update(change)
        return sessions.delete_sessions(_sessions_of_key(ended[0]))

    async def turn_off_signed_by(self, kid: str) -> int:
        """Turn off every person's key the gateway key *kid* signed; how many. The caller ends their sessions."""
        struck: list[str] = []

        def change(users: dict[str, Any]) -> dict[str, Any]:
            for username, record in list(users.items()):
                key = current_key(record)
                if key is not None and key.get("kid") == kid:
                    struck.append(username)
                    users[username] = {k: v for k, v in record.items() if k != "agent_keys"}
            return users

        await self._update(change)
        return len(struck)

    # -- what every agent request runs -----------------------------------------------------------

    def check(self, username: str, jti: str, kid: str | None = None) -> CheckedKey:
        """The account's live key *jti* and the role it acts at now.

        A stat of the users file when nothing has changed (the repository's cache).

        Raises:
            AgentKeyRefused: Gone, expired or idle.
        """
        record = self._repository.load().get(username)
        users = {username: record} if record is not None else {}
        return check_key(users, username, jti, clock.now(), kid)

    async def touch(self, username: str, jti: str) -> None:
        """Record the key's use, to the hour: at most one write an hour per key."""
        now = clock.now()
        record = self._repository.load().get(username)
        key = current_key(record)
        if key is None or key.get("jti") != jti or not should_write_last_used(key, now):
            return

        def change(users: dict[str, Any]) -> dict[str, Any]:
            current = users.get(username)
            held = current_key(current)
            if current is None or held is None or held.get("jti") != jti:
                return users  # rotated or removed meanwhile: nothing to record
            users[username] = {**current, "agent_keys": [{**held, "last_used": last_used_stamp(now)}]}
            return users

        await self._update(change)

    def refusal(self, reason: str, gateway: str) -> str:
        """What the agent is told when its key is refused, naming the gateway and an owner."""
        return refusal_text(reason, gateway, first_owner_name(self._repository.load()))

    async def _update(self, change: UsersChange) -> dict[str, Any]:
        """Apply *change* to the users file under its lock, in a worker thread; the users saved."""
        return await asyncio.to_thread(self._repository.update, change)

    @staticmethod
    def _shown(record: dict[str, Any]) -> dict[str, Any]:
        view = key_view(record, clock.now())
        assert view is not None  # the record was just written with a key
        return view
