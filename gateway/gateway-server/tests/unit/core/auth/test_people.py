# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What the Users page shows of a person, and the version that guards each owner's change."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.core.auth.people import (
    KEY_UNUSED_LIMIT,
    InvalidPersonError,
    PasswordRuleError,
    agent_key_summary,
    check_display_name,
    check_new_password,
    check_role,
    check_username,
    person_view,
    version_of,
)

pytestmark = pytest.mark.unit

NOW = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)


def _key(**overrides: str) -> dict[str, str]:
    key = {
        "jti": "k1",
        "created_at": (NOW - timedelta(days=10)).isoformat(),
        "expires_at": (NOW + timedelta(days=300)).isoformat(),
        "cap": "operator",
        "last_used": (NOW - timedelta(days=1)).isoformat(),
    }
    return {**key, **overrides}


def test_the_version_changes_with_what_an_owner_sees() -> None:
    record = {"hash": "h1", "role": "viewer", "display_name": "Riley Park"}
    base = version_of(record, None)
    assert version_of({**record, "role": "operator"}, None) != base
    assert version_of({**record, "display_name": "Riley P."}, None) != base
    assert version_of({k: v for k, v in record.items() if k != "hash"}, None) != base
    assert version_of(record, {"purpose": "invite", "issued_at": "t1"}) != base
    assert version_of(record, {"purpose": "invite", "issued_at": "t1"}) != version_of(
        record, {"purpose": "invite", "issued_at": "t2"}
    )
    assert version_of({**record, "agent_keys": [_key()]}, None) != base


def test_the_version_ignores_a_new_password_hash_and_a_keys_last_use() -> None:
    record = {"hash": "h1", "role": "viewer", "agent_keys": [_key()]}
    assert version_of({**record, "hash": "h2"}, None) == version_of(record, None)
    later = {**record, "agent_keys": [_key(last_used=NOW.isoformat())]}
    assert version_of(later, None) == version_of(record, None)


@pytest.mark.parametrize(
    ("key", "state"),
    [
        (_key(), "active"),
        (_key(expires_at=(NOW - timedelta(seconds=1)).isoformat()), "expired"),
        (_key(expires_at=NOW.isoformat()), "expired"),
        (_key(expires_at="never"), "expired"),
        (_key(last_used=(NOW - KEY_UNUSED_LIMIT).isoformat()), "unused"),
        (_key(last_used=(NOW - KEY_UNUSED_LIMIT + timedelta(hours=1)).isoformat()), "active"),
    ],
)
def test_a_keys_state(key: dict[str, str], state: str) -> None:
    summary = agent_key_summary({"role": "operator", "agent_keys": [key]}, NOW)
    assert summary is not None
    assert summary["state"] == state


def test_a_key_never_used_counts_from_when_it_was_made() -> None:
    key = _key(created_at=(NOW - KEY_UNUSED_LIMIT).isoformat())
    del key["last_used"]
    summary = agent_key_summary({"role": "operator", "agent_keys": [key]}, NOW)
    assert summary is not None
    assert summary["state"] == "unused"


@pytest.mark.parametrize(
    ("role", "cap", "acting"),
    [
        ("owner", "operator", "operator"),
        ("owner", "viewer", "viewer"),
        ("operator", "operator", "operator"),
        ("viewer", "operator", "viewer"),
        ("owner", "owner", "operator"),
        ("owner", "nonsense", "viewer"),
    ],
)
def test_a_key_acts_at_the_lowest_of_role_cap_and_operator(role: str, cap: str, acting: str) -> None:
    summary = agent_key_summary({"role": role, "agent_keys": [_key(cap=cap)]}, NOW)
    assert summary is not None
    assert summary["acting_role"] == acting


@pytest.mark.parametrize("keys", [None, [], "k", ["k"]])
def test_no_key_shows_as_none(keys: object) -> None:
    assert agent_key_summary({"role": "owner", "agent_keys": keys}, NOW) is None


def test_a_row_carries_no_secret() -> None:
    row = person_view("riley.park", {"hash": "$argon2id$secret", "role": "viewer"}, None, NOW)
    assert row["password_set"] is True
    assert row["display_name"] == "riley.park"
    assert "$argon2id$secret" not in str(row)


@pytest.mark.parametrize("username", ["", "../etc", ".hidden", "a b", "x" * 65, "riley\n"])
def test_an_invalid_username_is_refused(username: str) -> None:
    with pytest.raises(InvalidPersonError):
        check_username(username)


def test_a_name_is_trimmed_and_capped() -> None:
    assert check_display_name("  Riley   Park ") == "Riley Park"
    with pytest.raises(InvalidPersonError):
        check_display_name(" \t ")
    with pytest.raises(InvalidPersonError):
        check_display_name("x" * 81)


def test_a_role_is_one_of_three() -> None:
    assert check_role("owner").value == "owner"
    with pytest.raises(InvalidPersonError):
        check_role("admin")


def test_a_password_has_eight_characters_and_matches_its_confirmation() -> None:
    assert check_new_password("12345678", "12345678") == "12345678"
    with pytest.raises(PasswordRuleError):
        check_new_password("1234567")
    with pytest.raises(PasswordRuleError):
        check_new_password("12345678", "12345679")
