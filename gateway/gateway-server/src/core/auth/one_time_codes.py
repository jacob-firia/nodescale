# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""One-time codes an owner gives a person: to set a first password, or a new one after a reset.

A code has the setup code's form (12 symbols of the same alphabet, shown as
``XXXX-XXXX-XXXX``, from ``first_owner.new_code``) and only its Argon2 hash is
stored, in the pending-codes file beside the users file, one entry per person:
``{"hash", "purpose", "issued_at", "expires_at"}``. Each code names one person,
works once and stops after ``CODE_LIFETIME``; a new code for a person replaces
their old one, and removing the person deletes it. The functions here take the
pending codes as they are and return them as they will be, so the caller runs
them while the users file is locked and saves the result there.

The welcome page that spends a code allows ``MAX_WRONG_CODES`` wrong codes a
minute from one client address, and then refuses even the right code until
the minute has passed. That limit is its own: a flood of wrong welcome codes
never touches the setup claim's limit.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from src.core.auth.first_owner import new_code, normalize_code
from src.core.shared import clock

if TYPE_CHECKING:
    from collections.abc import Callable

CODE_LIFETIME = timedelta(days=7)
MAX_WRONG_CODES = 5
WRONG_CODE_WINDOW_S = 60.0
# The most client addresses a WrongCodeLimiter remembers at once.
MAX_TRACKED_ADDRESSES = 4096

# Pending codes: username to its entry.
PendingCodes = dict[str, dict[str, Any]]


class CodePurpose(StrEnum):
    """Why a person holds a code: a first password, or a new one after a reset."""

    INVITE = "invite"
    RESET = "reset"


def _when(text: object) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def is_live(entry: dict[str, Any], now: datetime) -> bool:
    """Whether *entry* is a code that still works: it has a hash and has not expired."""
    expires = _when(entry.get("expires_at"))
    return isinstance(entry.get("hash"), str) and expires is not None and now < expires


def live_codes(codes: PendingCodes, now: datetime) -> PendingCodes:
    """*codes* without the ones that have stopped working."""
    return {name: entry for name, entry in codes.items() if is_live(entry, now)}


def issue(
    codes: PendingCodes, username: str, purpose: CodePurpose, now: datetime, hash_code: Callable[[str], str]
) -> tuple[PendingCodes, str]:
    """A new code for *username*, replacing any they held; the codes to save, and the code to show once."""
    code = new_code()
    entry = {
        "hash": hash_code(code),
        "purpose": purpose.value,
        "issued_at": now.isoformat(timespec="seconds"),
        "expires_at": (now + CODE_LIFETIME).isoformat(timespec="seconds"),
    }
    return {**live_codes(codes, now), username: entry}, code


def withdraw(codes: PendingCodes, username: str, now: datetime) -> PendingCodes:
    """*codes* without *username*'s code (and without any that have stopped working)."""
    return {name: entry for name, entry in live_codes(codes, now).items() if name != username}


def holder(codes: PendingCodes, typed: str, now: datetime, verify: Callable[[str, str], bool]) -> str | None:
    """The person whose live code *typed* is, or ``None``.

    Dashes, spaces and case in *typed* are ignored, as on the setup claim. An
    expired code matches no one, so it fails exactly as a wrong one does.
    """
    code = normalize_code(typed)
    if not code:
        return None
    for name, entry in live_codes(codes, now).items():
        try:
            if verify(code, entry["hash"]):
                return name
        except (ValueError, TypeError):
            continue
    return None


class WrongCodeLimiter:
    """Wrong codes (or passwords) per client address, over a sliding minute, on the gateway's monotonic clock.

    It holds at most ``MAX_TRACKED_ADDRESSES`` addresses, so a caller with many
    addresses cannot grow it without end: a new address first clears the ones
    whose minute has passed, and if that is not enough, the address counted
    longest ago is forgotten.
    """

    def __init__(self, monotonic: Callable[[], float] = clock.monotonic) -> None:
        self._monotonic = monotonic
        self._wrong: dict[str, deque[float]] = {}

    def blocked(self, address: str) -> bool:
        """Whether *address* has used up its wrong codes for this minute."""
        times = self._wrong.get(address)
        if times is None:
            return False
        cutoff = self._monotonic() - WRONG_CODE_WINDOW_S
        while times and times[0] <= cutoff:
            times.popleft()
        if not times:
            del self._wrong[address]
            return False
        return len(times) >= MAX_WRONG_CODES

    def wrong(self, address: str) -> None:
        """Count one wrong code from *address*."""
        now = self._monotonic()
        if address not in self._wrong and len(self._wrong) >= MAX_TRACKED_ADDRESSES:
            self._make_room(now)
        self._wrong.setdefault(address, deque()).append(now)

    def _make_room(self, now: float) -> None:
        cutoff = now - WRONG_CODE_WINDOW_S
        for address in [a for a, times in self._wrong.items() if not times or times[-1] <= cutoff]:
            del self._wrong[address]
        while len(self._wrong) >= MAX_TRACKED_ADDRESSES:
            del self._wrong[next(iter(self._wrong))]
