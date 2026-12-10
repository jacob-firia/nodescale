# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for AuthManager and SessionStore."""

from __future__ import annotations

import json
import tempfile
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from src.core.auth.exceptions import InvalidCredentialsException
from src.core.shared.clock import TestClock, reset_clock, set_clock
from src.infrastructure.auth.auth_rules import pwd_context
from src.infrastructure.auth.session_store import SessionStore
from src.infrastructure.auth.users_file_auth import users_file_auth

if TYPE_CHECKING:
    from src.core.auth.use_cases.auth_service import AuthManager

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_users_file(users: dict[str, Any]) -> tuple[Path, tempfile.TemporaryDirectory]:  # type: ignore[type-arg]
    """Write a users.json to a temp dir. Caller must cleanup tmpdir."""
    tmpdir = tempfile.TemporaryDirectory()
    path = Path(tmpdir.name) / "users.json"
    path.write_text(json.dumps(users))
    return path, tmpdir


def _hashed(password: str) -> str:
    return pwd_context.hash(password)


def _make_auth_manager(users: dict[str, Any]) -> tuple[AuthManager, tempfile.TemporaryDirectory]:  # type: ignore[type-arg]
    path, tmpdir = _make_users_file(users)
    return users_file_auth(path), tmpdir


# ---------------------------------------------------------------------------
# AuthManager
# ---------------------------------------------------------------------------


class TestAuthManagerVerifyCredentials:
    """Tests for AuthManager.verify_credentials."""

    def test_valid_credentials_return_user_data(self) -> None:
        manager, tmpdir = _make_auth_manager({"alice": {"hash": _hashed("secret"), "is_admin": True}})
        try:
            result = manager.verify_credentials("alice", "secret")
            assert result["username"] == "alice"
            assert result["is_admin"] is True
        finally:
            tmpdir.cleanup()

    @pytest.mark.parametrize(
        ("record", "role"),
        [
            ({"is_admin": True}, "owner"),
            ({"is_admin": False}, "operator"),
            ({}, "operator"),
            ({"role": "viewer"}, "viewer"),
            ({"role": "operator", "is_admin": True}, "operator"),
            ({"role": "owner", "is_admin": False}, "owner"),
            ({"role": "superuser", "is_admin": True}, "owner"),
        ],
    )
    def test_login_carries_the_role(self, record: dict[str, Any], role: str) -> None:
        """A record's role wins; one written before roles is read by its admin flag."""
        manager, tmpdir = _make_auth_manager({"alice": {"hash": _hashed("pw"), **record}})
        try:
            result = manager.verify_credentials("alice", "pw")
            assert result["role"] == role
            assert result["is_admin"] is (role == "owner")
        finally:
            tmpdir.cleanup()

    def test_display_name_falls_back_to_username(self) -> None:
        manager, tmpdir = _make_auth_manager({"bob": {"hash": _hashed("pw"), "is_admin": False}})
        try:
            result = manager.verify_credentials("bob", "pw")
            assert result["display_name"] == "bob"
        finally:
            tmpdir.cleanup()

    def test_display_name_uses_stored_value_when_present(self) -> None:
        manager, tmpdir = _make_auth_manager(
            {"alice": {"hash": _hashed("pw"), "is_admin": False, "display_name": "Alice Smith"}}
        )
        try:
            result = manager.verify_credentials("alice", "pw")
            assert result["display_name"] == "Alice Smith"
        finally:
            tmpdir.cleanup()

    def test_wrong_password_raises(self) -> None:
        manager, tmpdir = _make_auth_manager({"alice": {"hash": _hashed("correct"), "is_admin": False}})
        try:
            with pytest.raises(InvalidCredentialsException):
                manager.verify_credentials("alice", "wrong")
        finally:
            tmpdir.cleanup()

    def test_unknown_user_raises(self) -> None:
        manager, tmpdir = _make_auth_manager({})
        try:
            with pytest.raises(InvalidCredentialsException):
                manager.verify_credentials("ghost", "any")
        finally:
            tmpdir.cleanup()

    def test_user_without_hash_raises(self) -> None:
        manager, tmpdir = _make_auth_manager(
            {"broken": {"is_admin": False}}  # no "hash" key
        )
        try:
            with pytest.raises(InvalidCredentialsException):
                manager.verify_credentials("broken", "pw")
        finally:
            tmpdir.cleanup()

    def test_is_admin_defaults_to_false(self) -> None:
        manager, tmpdir = _make_auth_manager(
            {"nonadmin": {"hash": _hashed("pw")}}  # no "is_admin" key
        )
        try:
            result = manager.verify_credentials("nonadmin", "pw")
            assert result["is_admin"] is False
        finally:
            tmpdir.cleanup()

    def test_invalid_hash_value_raises(self) -> None:
        manager, tmpdir = _make_auth_manager({"user": {"hash": "not-a-real-argon2-hash", "is_admin": False}})
        try:
            with pytest.raises(InvalidCredentialsException):
                manager.verify_credentials("user", "anything")
        finally:
            tmpdir.cleanup()


# ---------------------------------------------------------------------------
# SessionStore
# ---------------------------------------------------------------------------


class TestSessionStoreCreateSession:
    """Tests for SessionStore.create_session."""

    def setup_method(self) -> None:
        self._clock = TestClock(start=1_700_000_000.0)
        set_clock(self._clock)

    def teardown_method(self) -> None:
        reset_clock()

    def test_returns_string_token(self) -> None:
        store = SessionStore()
        token = store.create_session({"username": "alice", "is_admin": False})
        assert isinstance(token, str)
        assert len(token) > 0

    def test_tokens_are_unique(self) -> None:
        store = SessionStore()
        t1 = store.create_session({"username": "a"})
        t2 = store.create_session({"username": "b"})
        assert t1 != t2

    def test_session_stored_under_returned_id(self) -> None:
        store = SessionStore()
        user = {"username": "alice", "is_admin": True}
        token = store.create_session(user)
        assert token in store.sessions

    def test_session_contains_user_data(self) -> None:
        store = SessionStore()
        user = {"username": "alice", "is_admin": True}
        token = store.create_session(user)
        assert store.sessions[token]["user"] == user

    def test_session_expiry_matches_ttl(self) -> None:
        store = SessionStore()
        token = store.create_session({"username": "u"}, ttl_hours=2)
        now = self._clock.now()
        expected_expiry = now + timedelta(hours=2)
        assert store.sessions[token]["expires_at"] == expected_expiry


class TestSessionStoreGetSession:
    """Tests for SessionStore.get_session."""

    def setup_method(self) -> None:
        self._clock = TestClock(start=1_700_000_000.0)
        set_clock(self._clock)

    def teardown_method(self) -> None:
        reset_clock()

    def test_returns_session_for_valid_id(self) -> None:
        store = SessionStore()
        user = {"username": "alice", "is_admin": False}
        token = store.create_session(user)
        session = store.get_session(token)
        assert session is not None
        assert session["user"] == user

    def test_returns_none_for_unknown_id(self) -> None:
        store = SessionStore()
        assert store.get_session("nonexistent-token") is None

    def test_returns_none_for_empty_string(self) -> None:
        store = SessionStore()
        assert store.get_session("") is None

    def test_returns_none_for_expired_session(self) -> None:
        store = SessionStore()
        token = store.create_session({"username": "alice"}, ttl_hours=1)
        # Advance past expiry
        self._clock.advance(3601.0)
        assert store.get_session(token) is None

    def test_expired_session_is_deleted(self) -> None:
        store = SessionStore()
        token = store.create_session({"username": "alice"}, ttl_hours=1)
        self._clock.advance(3601.0)
        store.get_session(token)
        assert token not in store.sessions

    def test_session_at_exact_expiry_boundary_is_expired(self) -> None:
        """expires_at <= now() means expired (boundary is expired)."""
        store = SessionStore()
        token = store.create_session({"username": "alice"}, ttl_hours=1)
        # Advance exactly to expiry
        self._clock.advance(3600.0)
        assert store.get_session(token) is None

    def test_session_just_before_expiry_is_valid(self) -> None:
        store = SessionStore()
        token = store.create_session({"username": "alice"}, ttl_hours=1)
        self._clock.advance(3599.0)
        assert store.get_session(token) is not None


class TestSessionStoreDeleteSession:
    """Tests for SessionStore.delete_session."""

    def setup_method(self) -> None:
        set_clock(TestClock(start=1_700_000_000.0))

    def teardown_method(self) -> None:
        reset_clock()

    def test_deletes_existing_session(self) -> None:
        store = SessionStore()
        token = store.create_session({"username": "alice"})
        store.delete_session(token)
        assert token not in store.sessions

    def test_delete_nonexistent_session_is_a_noop(self) -> None:
        store = SessionStore()
        store.delete_session("does-not-exist")  # must not raise

    def test_deleted_session_is_not_retrievable(self) -> None:
        store = SessionStore()
        token = store.create_session({"username": "alice"})
        store.delete_session(token)
        assert store.get_session(token) is None


class TestSessionStoreCleanupExpired:
    """Tests for SessionStore.cleanup_expired."""

    def setup_method(self) -> None:
        self._clock = TestClock(start=1_700_000_000.0)
        set_clock(self._clock)

    def teardown_method(self) -> None:
        reset_clock()

    def test_returns_zero_when_nothing_expired(self) -> None:
        store = SessionStore()
        store.create_session({"username": "alice"}, ttl_hours=24)
        count = store.cleanup_expired()
        assert count == 0

    def test_removes_expired_sessions(self) -> None:
        store = SessionStore()
        expired_token = store.create_session({"username": "alice"}, ttl_hours=1)
        self._clock.advance(3601.0)
        count = store.cleanup_expired()
        assert count == 1
        assert expired_token not in store.sessions

    def test_keeps_valid_sessions(self) -> None:
        store = SessionStore()
        valid_token = store.create_session({"username": "bob"}, ttl_hours=24)
        expired_token = store.create_session({"username": "alice"}, ttl_hours=1)
        self._clock.advance(3601.0)
        store.cleanup_expired()
        assert valid_token in store.sessions
        assert expired_token not in store.sessions

    def test_returns_count_of_removed_sessions(self) -> None:
        store = SessionStore()
        store.create_session({"username": "a"}, ttl_hours=1)
        store.create_session({"username": "b"}, ttl_hours=1)
        store.create_session({"username": "c"}, ttl_hours=24)
        self._clock.advance(3601.0)
        count = store.cleanup_expired()
        assert count == 2

    def test_empty_store_returns_zero(self) -> None:
        store = SessionStore()
        assert store.cleanup_expired() == 0


# The auth exceptions are plain exceptions, with no ApiError base and no
# .status / .title / .type_uri attributes. Their plain-Exception
# contract and HTTP translation are covered by:
#   - tests/unit/core/auth/test_auth_exceptions.py
#   - the error handlers' registrations (src/infrastructure/errors/handler_registrations.py)
