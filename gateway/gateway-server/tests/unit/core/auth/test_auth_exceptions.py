# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for src.core.auth.exceptions — no HTTP dependence."""

import pytest

from src.core.auth.exceptions.auth_exceptions import (
    InvalidCredentialsException,
    SessionNotFoundException,
)


@pytest.mark.unit
class TestInvalidCredentialsException:
    def test_is_plain_exception_subclass(self):
        """Should NOT inherit from ApiError; only from Exception."""
        from src.infrastructure.errors import ApiError

        exc = InvalidCredentialsException()
        assert isinstance(exc, Exception)
        assert not isinstance(exc, ApiError)

    def test_default_message(self):
        exc = InvalidCredentialsException()
        assert "Invalid username or password" in str(exc)


@pytest.mark.unit
class TestSessionNotFoundException:
    def test_is_plain_exception_subclass(self):
        """Should NOT inherit from ApiError; only from Exception."""
        from src.infrastructure.errors import ApiError

        exc = SessionNotFoundException()
        assert isinstance(exc, Exception)
        assert not isinstance(exc, ApiError)

    def test_default_message(self):
        exc = SessionNotFoundException()
        assert "Session not found or expired" in str(exc)
