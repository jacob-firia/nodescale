# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The session store: an exact end for a session, and finding or ending sessions by their user."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.infrastructure.auth.session_store import SessionStore

pytestmark = pytest.mark.unit


def test_a_session_can_end_at_an_exact_time() -> None:
    store = SessionStore()
    soon = datetime.now(UTC) + timedelta(minutes=5)
    session_id = store.create_session({"username": "a"}, expires_at=soon)
    assert store.get_session(session_id)["expires_at"] == soon

    past = datetime.now(UTC) - timedelta(seconds=1)
    assert store.get_session(store.create_session({"username": "b"}, expires_at=past)) is None


def test_find_session_returns_only_a_live_match() -> None:
    store = SessionStore()
    store.create_session({"agent_token_jti": "j1"}, expires_at=datetime.now(UTC) - timedelta(seconds=1))
    assert store.find_session(lambda user: user.get("agent_token_jti") == "j1") is None

    live = store.create_session({"agent_token_jti": "j1"})
    store.create_session({"agent_token_jti": "j2"})
    assert store.find_session(lambda user: user.get("agent_token_jti") == "j1") == live
    assert store.find_session(lambda user: user.get("agent_token_jti") == "j3") is None


def test_delete_sessions_ends_every_match_and_counts_them() -> None:
    store = SessionStore()
    a = store.create_session({"kid": "k1"})
    b = store.create_session({"kid": "k1"})
    other = store.create_session({"kid": "k2"})
    assert store.delete_sessions(lambda user: user.get("kid") == "k1") == 2
    assert store.get_session(a) is None
    assert store.get_session(b) is None
    assert store.get_session(other) is not None
    assert store.delete_sessions(lambda user: user.get("kid") == "k1") == 0
