# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""One-time codes: each names one person, works until it expires, and a new one replaces the old.

The hash here is a stand-in so the rules can be read on their own; the store
and the routes use the gateway's Argon2.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.core.auth.first_owner import ALPHABET, CODE_LENGTH, display_code
from src.core.auth.one_time_codes import (
    CODE_LIFETIME,
    MAX_TRACKED_ADDRESSES,
    MAX_WRONG_CODES,
    WRONG_CODE_WINDOW_S,
    CodePurpose,
    WrongCodeLimiter,
    holder,
    issue,
    live_codes,
    withdraw,
)

pytestmark = pytest.mark.unit

NOW = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)


def _hash(code: str) -> str:
    return f"h:{code}"


def _verify(code: str, hashed: str) -> bool:
    return hashed == f"h:{code}"


def test_a_code_has_the_setup_codes_form_and_only_its_hash_is_kept() -> None:
    codes, code = issue({}, "priya.shah", CodePurpose.INVITE, NOW, _hash)
    assert len(code) == CODE_LENGTH
    assert set(code) <= set(ALPHABET)
    entry = codes["priya.shah"]
    assert entry == {
        "hash": f"h:{code}",
        "purpose": "invite",
        "issued_at": "2026-11-20T09:00:00+00:00",
        "expires_at": "2026-11-27T09:00:00+00:00",
    }
    assert code not in str({k: v for k, v in entry.items() if k != "hash"})


def test_the_code_names_its_holder_whatever_dashes_spaces_or_case_were_typed() -> None:
    codes, code = issue({}, "priya.shah", CodePurpose.INVITE, NOW, _hash)
    assert holder(codes, code, NOW, _verify) == "priya.shah"
    assert holder(codes, display_code(code).lower().replace("-", " - "), NOW, _verify) == "priya.shah"


@pytest.mark.parametrize("typed", ["", "----", "2222-2222-2222", "not a code at all"])
def test_a_wrong_code_names_no_one(typed: str) -> None:
    codes, _ = issue({}, "priya.shah", CodePurpose.INVITE, NOW, _hash)
    assert holder(codes, typed, NOW, _verify) is None


def test_one_persons_code_names_them_and_never_another() -> None:
    codes, priya = issue({}, "priya.shah", CodePurpose.INVITE, NOW, _hash)
    codes, jamie = issue(codes, "jamie.chen", CodePurpose.RESET, NOW, _hash)
    assert holder(codes, priya, NOW, _verify) == "priya.shah"
    assert holder(codes, jamie, NOW, _verify) == "jamie.chen"


def test_a_code_stops_at_its_expiry_and_not_a_moment_before() -> None:
    codes, code = issue({}, "priya.shah", CodePurpose.INVITE, NOW, _hash)
    assert holder(codes, code, NOW + CODE_LIFETIME - timedelta(seconds=1), _verify) == "priya.shah"
    assert holder(codes, code, NOW + CODE_LIFETIME, _verify) is None
    assert holder(codes, code, NOW + CODE_LIFETIME + timedelta(minutes=1), _verify) is None
    assert live_codes(codes, NOW + CODE_LIFETIME) == {}


def test_a_new_code_for_a_person_replaces_their_old_one() -> None:
    codes, old = issue({}, "priya.shah", CodePurpose.INVITE, NOW, _hash)
    codes, new = issue(codes, "priya.shah", CodePurpose.RESET, NOW, _hash)
    assert holder(codes, old, NOW, _verify) is None
    assert holder(codes, new, NOW, _verify) == "priya.shah"
    assert codes["priya.shah"]["purpose"] == "reset"


def test_withdrawing_a_persons_code_leaves_the_others() -> None:
    codes, priya = issue({}, "priya.shah", CodePurpose.INVITE, NOW, _hash)
    codes, jamie = issue(codes, "jamie.chen", CodePurpose.INVITE, NOW, _hash)
    codes = withdraw(codes, "priya.shah", NOW)
    assert holder(codes, priya, NOW, _verify) is None
    assert holder(codes, jamie, NOW, _verify) == "jamie.chen"


def test_an_entry_with_no_hash_or_a_bad_expiry_works_for_no_one() -> None:
    codes = {
        "a": {"purpose": "invite", "expires_at": "2026-11-27T09:00:00+00:00"},
        "b": {"hash": "h:X", "purpose": "invite", "expires_at": "next week"},
        "c": {"hash": "h:X", "purpose": "invite"},
    }
    assert live_codes(codes, NOW) == {}
    assert holder(codes, "X", NOW, _verify) is None


class _Monotonic:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def test_the_limiter_blocks_an_address_after_five_wrong_codes_in_a_minute_and_only_that_address() -> None:
    t = _Monotonic()
    limiter = WrongCodeLimiter(t)
    for _ in range(MAX_WRONG_CODES - 1):
        limiter.wrong("10.0.0.5")
    assert not limiter.blocked("10.0.0.5")
    limiter.wrong("10.0.0.5")
    assert limiter.blocked("10.0.0.5")
    assert not limiter.blocked("10.0.0.6")
    t.t += WRONG_CODE_WINDOW_S - 1
    assert limiter.blocked("10.0.0.5")
    t.t += 1
    assert not limiter.blocked("10.0.0.5")


def test_the_limiter_forgets_addresses_whose_minute_has_passed_before_it_grows_past_its_bound() -> None:
    t = _Monotonic()
    limiter = WrongCodeLimiter(t)
    for i in range(MAX_TRACKED_ADDRESSES):
        limiter.wrong(f"old-{i}")
    t.t += WRONG_CODE_WINDOW_S
    for _ in range(MAX_WRONG_CODES):
        limiter.wrong("10.0.0.5")
    assert limiter.blocked("10.0.0.5")
    assert len(limiter._wrong) == 1


def test_a_full_limiter_forgets_the_address_counted_longest_ago() -> None:
    t = _Monotonic()
    limiter = WrongCodeLimiter(t)
    for _ in range(MAX_WRONG_CODES):
        limiter.wrong("first")
    for i in range(MAX_TRACKED_ADDRESSES - 1):
        limiter.wrong(f"later-{i}")
    assert limiter.blocked("first")
    limiter.wrong("one-more")
    assert len(limiter._wrong) == MAX_TRACKED_ADDRESSES
    assert not limiter.blocked("first")
    assert "later-0" in limiter._wrong
