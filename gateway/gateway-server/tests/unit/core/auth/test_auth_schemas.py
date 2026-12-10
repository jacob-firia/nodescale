# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for auth Pydantic schemas."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.api.schemas import LoginRequest
from src.api.schemas.auth.auth_schemas import (
    CurrentUserResponse,
    LoginResponse,
    LogoutResponse,
)

pytestmark = pytest.mark.unit


class TestLoginRequest:
    """Tests for LoginRequest schema validation."""

    def test_accepts_valid_credentials(self) -> None:
        req = LoginRequest(username="admin", password="secret")
        assert req.username == "admin"
        assert req.password == "secret"  # noqa: S105 — test fixture, not a real credential

    def test_accepts_camel_case_input(self) -> None:
        """CamelModel allows populate_by_name — both aliases work."""
        req = LoginRequest(username="user", password="pass")
        assert req.username == "user"

    def test_requires_username(self) -> None:
        with pytest.raises(ValidationError):
            LoginRequest(password="pass")  # type: ignore[call-arg]

    def test_requires_password(self) -> None:
        with pytest.raises(ValidationError):
            LoginRequest(username="user")  # type: ignore[call-arg]

    def test_empty_string_username_is_valid(self) -> None:
        """Pydantic allows empty strings unless a validator rejects them."""
        req = LoginRequest(username="", password="pass")
        assert req.username == ""

    def test_serializes_to_camel_case(self) -> None:
        """LoginRequest fields are already single words — no alias change."""
        req = LoginRequest(username="admin", password="pw")
        data = req.model_dump(by_alias=True)
        assert "username" in data
        assert "password" in data


class TestLoginResponse:
    """Tests for LoginResponse schema."""

    def test_accepts_valid_response(self) -> None:
        resp = LoginResponse(
            message="Login successful",
            user={"username": "admin", "is_admin": True},
        )
        assert resp.message == "Login successful"
        assert resp.user["username"] == "admin"

    def test_requires_message(self) -> None:
        with pytest.raises(ValidationError):
            LoginResponse(user={"username": "x"})  # type: ignore[call-arg]

    def test_requires_user(self) -> None:
        with pytest.raises(ValidationError):
            LoginResponse(message="ok")  # type: ignore[call-arg]

    def test_user_can_be_any_dict(self) -> None:
        resp = LoginResponse(message="ok", user={"arbitrary": "data", "nested": {"a": 1}})
        assert resp.user["arbitrary"] == "data"


class TestLogoutResponse:
    """Tests for LogoutResponse schema."""

    def test_accepts_valid_message(self) -> None:
        resp = LogoutResponse(message="Logged out successfully")
        assert resp.message == "Logged out successfully"

    def test_requires_message(self) -> None:
        with pytest.raises(ValidationError):
            LogoutResponse()  # type: ignore[call-arg]

    def test_serializes_to_json(self) -> None:
        resp = LogoutResponse(message="bye")
        data = resp.model_dump(by_alias=True)
        assert data == {"message": "bye"}


class TestCurrentUserResponse:
    """Tests for CurrentUserResponse schema."""

    def test_accepts_valid_user(self) -> None:
        resp = CurrentUserResponse(username="alice", is_admin=False, display_name="Alice", role="operator")
        assert resp.username == "alice"
        assert resp.is_admin is False
        assert resp.display_name == "Alice"

    def test_admin_flag_true(self) -> None:
        resp = CurrentUserResponse(username="admin", is_admin=True, display_name="Admin", role="owner")
        assert resp.is_admin is True

    def test_requires_username(self) -> None:
        with pytest.raises(ValidationError):
            CurrentUserResponse(is_admin=False, display_name="Name")  # type: ignore[call-arg]

    def test_requires_is_admin(self) -> None:
        with pytest.raises(ValidationError):
            CurrentUserResponse(username="user", display_name="User")  # type: ignore[call-arg]

    def test_requires_role(self) -> None:
        with pytest.raises(ValidationError):
            CurrentUserResponse(username="user", is_admin=False, display_name="User")  # type: ignore[call-arg]

    def test_refuses_a_role_that_does_not_exist(self) -> None:
        with pytest.raises(ValidationError):
            CurrentUserResponse(username="user", is_admin=True, display_name="User", role="admin")  # type: ignore[arg-type]

    def test_serializes_role_unchanged(self) -> None:
        resp = CurrentUserResponse(username="user", is_admin=False, display_name="User", role="viewer")
        assert resp.model_dump(by_alias=True)["role"] == "viewer"

    def test_requires_display_name(self) -> None:
        with pytest.raises(ValidationError):
            CurrentUserResponse(username="user", is_admin=False)  # type: ignore[call-arg]

    def test_requires_a_known_role(self) -> None:
        with pytest.raises(ValidationError):
            CurrentUserResponse(username="user", is_admin=False, display_name="User")  # type: ignore[call-arg]
        with pytest.raises(ValidationError):
            CurrentUserResponse(username="user", is_admin=False, display_name="User", role="superuser")

    def test_serializes_display_name_to_camel_case(self) -> None:
        resp = CurrentUserResponse(username="user", is_admin=False, display_name="User One", role="viewer")
        data = resp.model_dump(by_alias=True)
        assert "displayName" in data
        assert data["displayName"] == "User One"

    def test_serializes_is_admin_to_camel_case(self) -> None:
        resp = CurrentUserResponse(username="user", is_admin=True, display_name="User", role="owner")
        data = resp.model_dump(by_alias=True)
        assert "isAdmin" in data
        assert data["isAdmin"] is True
