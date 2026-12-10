# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The rules of a person's agent key, with no server: acting role, cap, lifetime, idling and refusal text."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.core.auth.agent_keys import (
    KEY_LIFETIME,
    SESSION_LIMIT,
    AgentKeyRefused,
    CapTooHighError,
    acting_role,
    check_cap,
    check_key,
    cut,
    first_owner_name,
    last_used_stamp,
    new_key_record,
    refusal_text,
    session_expiry,
    should_write_last_used,
)
from src.core.auth.roles import Role

pytestmark = pytest.mark.unit

NOW = datetime(2026, 11, 20, 9, 30, tzinfo=UTC)


def _users(**keys: dict[str, object]) -> dict[str, dict[str, object]]:
    users: dict[str, dict[str, object]] = {
        "alex.morgan": {"role": "owner", "display_name": "Alex Morgan"},
        "jamie.chen": {"role": "operator", "display_name": "Jamie Chen"},
        "riley.park": {"role": "viewer"},
    }
    for name, key in keys.items():
        users[name.replace("_", ".")]["agent_keys"] = [key]
    return users


# -- Acting role and cap -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("role", "cap", "acting"),
    [
        (Role.VIEWER, Role.VIEWER, Role.VIEWER),
        (Role.VIEWER, Role.OPERATOR, Role.VIEWER),
        (Role.OPERATOR, Role.VIEWER, Role.VIEWER),
        (Role.OPERATOR, Role.OPERATOR, Role.OPERATOR),
        (Role.OWNER, Role.VIEWER, Role.VIEWER),
        (Role.OWNER, Role.OPERATOR, Role.OPERATOR),
        (Role.OWNER, Role.OWNER, Role.OPERATOR),
    ],
)
def test_a_key_acts_at_the_lowest_of_role_cap_and_operator(role: Role, cap: Role, acting: Role) -> None:
    assert acting_role(role, cap) is acting


@pytest.mark.parametrize(
    ("role", "cap", "allowed"),
    [
        (Role.VIEWER, "viewer", True),
        (Role.VIEWER, "operator", False),
        (Role.OPERATOR, "operator", True),
        (Role.OWNER, "operator", True),
        (Role.OWNER, "owner", False),
        (Role.OPERATOR, "owner", False),
        (Role.OWNER, "admin", False),
        (Role.OWNER, "", False),
    ],
)
def test_a_cap_may_not_exceed_the_persons_role_or_operator(role: Role, cap: str, allowed: bool) -> None:
    if allowed:
        assert check_cap(role, cap).value == cap
    else:
        with pytest.raises(CapTooHighError) as refused:
            check_cap(role, cap)
        assert refused.value.status == 400


# -- The record ---------------------------------------------------------------------------


def test_a_new_record_lasts_a_year_and_has_been_used_never() -> None:
    record = new_key_record("j1", "kid-1", Role.OPERATOR, NOW)
    assert record == {
        "jti": "j1",
        "kid": "kid-1",
        "created_at": NOW.isoformat(),
        "expires_at": (NOW + KEY_LIFETIME).isoformat(),
        "cap": "operator",
        "last_used": None,
    }
    assert timedelta(days=365) == KEY_LIFETIME


def test_last_used_is_rounded_down_to_the_hour_and_written_once_an_hour() -> None:
    assert last_used_stamp(NOW) == "2026-11-20T09:00:00+00:00"
    key = {"last_used": "2026-11-20T09:00:00+00:00"}
    assert not should_write_last_used(key, NOW)
    assert not should_write_last_used(key, NOW + timedelta(minutes=29))
    assert should_write_last_used(key, NOW + timedelta(minutes=30))
    assert should_write_last_used({"last_used": None}, NOW)
    assert should_write_last_used({}, NOW)


def test_a_session_lasts_a_day_or_until_the_key_expires() -> None:
    assert timedelta(hours=24) == SESSION_LIMIT
    assert session_expiry(NOW + KEY_LIFETIME, NOW) == NOW + SESSION_LIMIT
    assert session_expiry(NOW + timedelta(hours=3), NOW) == NOW + timedelta(hours=3)


# -- The check every exchange and every request runs --------------------------------------


def _key(**overrides: object) -> dict[str, object]:
    key: dict[str, object] = new_key_record("j1", "kid-1", Role.OPERATOR, NOW - timedelta(days=10))
    key["last_used"] = last_used_stamp(NOW - timedelta(days=1))
    key.update(overrides)
    return key


def test_a_live_key_passes_with_its_acting_role() -> None:
    checked = check_key(_users(jamie_chen=_key()), "jamie.chen", "j1", NOW)
    assert checked.acting is Role.OPERATOR
    assert checked.key["jti"] == "j1"


@pytest.mark.parametrize(
    ("users", "username", "jti", "reason"),
    [
        (_users(jamie_chen=_key()), "nobody", "j1", "stopped"),
        (_users(jamie_chen=_key()), "jamie.chen", "j2", "stopped"),
        (_users(jamie_chen=_key()), "alex.morgan", "j1", "stopped"),
        (_users(), "jamie.chen", "j1", "stopped"),
        (_users(jamie_chen=_key(expires_at=NOW.isoformat())), "jamie.chen", "j1", "expired"),
        (_users(jamie_chen=_key(expires_at="not a time")), "jamie.chen", "j1", "expired"),
        (_users(jamie_chen=_key(last_used=(NOW - timedelta(days=90)).isoformat())), "jamie.chen", "j1", "expired"),
        (
            _users(jamie_chen=_key(created_at=(NOW - timedelta(days=91)).isoformat(), last_used=None)),
            "jamie.chen",
            "j1",
            "expired",
        ),
    ],
)
def test_a_gone_expired_or_idle_key_is_refused_with_its_reason(
    users: dict[str, dict[str, object]], username: str, jti: str, reason: str
) -> None:
    with pytest.raises(AgentKeyRefused) as refused:
        check_key(users, username, jti, NOW)
    assert refused.value.reason == reason


def test_a_key_used_on_day_89_runs_another_90_days() -> None:
    key = _key(last_used=last_used_stamp(NOW - timedelta(days=89)))
    assert check_key(_users(jamie_chen=key), "jamie.chen", "j1", NOW).acting is Role.OPERATOR


def test_a_demoted_person_keeps_the_key_at_the_lower_role() -> None:
    users = _users(jamie_chen=_key())
    users["jamie.chen"]["role"] = "viewer"
    assert check_key(users, "jamie.chen", "j1", NOW).acting is Role.VIEWER


# -- What the agent is told -----------------------------------------------------------------


def test_cut_keeps_short_names_and_ends_long_ones_in_three_dots() -> None:
    assert cut("Short", 24) == "Short"
    assert cut("x" * 24, 24) == "x" * 24
    assert cut("x" * 25, 24) == "x" * 21 + "..."


def test_the_first_owner_by_username_is_named_by_display_name_else_username() -> None:
    users = _users()
    users["aaron"] = {"role": "owner"}
    assert first_owner_name(users) == "aaron"
    del users["aaron"]
    assert first_owner_name(users) == "Alex Morgan"
    assert first_owner_name({"x": {"role": "viewer"}}) == "an owner"


GATEWAY_24 = "North Field Gateway 0001"
OWNER_19 = "Alexandra Morgan Jr"


@pytest.mark.parametrize(
    ("reason", "text"),
    [
        (
            "stopped",
            f"Agent key for {GATEWAY_24} stopped. Ask {OWNER_19} or make a new one on Connect an Agent.",
        ),
        (
            "expired",
            f"Agent key for {GATEWAY_24} expired. Make a new one on Connect an Agent or ask {OWNER_19}.",
        ),
        ("old", f"Old agent token. Make a key on Connect an Agent at {GATEWAY_24} or ask {OWNER_19}."),
    ],
)
def test_each_refusal_names_the_gateway_and_an_owner_in_110_ascii_characters(reason: str, text: str) -> None:
    assert (len(GATEWAY_24), len(OWNER_19)) == (24, 19)
    rendered = refusal_text(reason, GATEWAY_24, OWNER_19)
    assert rendered == text
    assert len(rendered) <= 110
    assert rendered.isascii()


@pytest.mark.parametrize("reason", ["stopped", "expired", "old"])
def test_long_or_non_ascii_names_are_cut_and_kept_ascii(reason: str) -> None:
    rendered = refusal_text(reason, "Cold Storage North Distribution Centre 7", "Zoë Ångström-Fitzwilliam Jr")
    assert len(rendered) <= 110
    assert rendered.isascii()
    assert "Cold Storage North Di..." in rendered
