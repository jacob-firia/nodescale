# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for src.core.overlays.exceptions — no HTTP dependence."""

import pytest

from src.core.overlays.exceptions.overlay_exceptions import (
    InvalidFileTypeError,
    OverlayNotFoundError,
)


@pytest.mark.unit
class TestOverlayNotFoundError:
    def test_is_plain_exception_subclass(self):
        from src.infrastructure.errors import ApiError

        exc = OverlayNotFoundError()
        assert isinstance(exc, Exception)
        assert not isinstance(exc, ApiError)


@pytest.mark.unit
class TestInvalidFileTypeError:
    def test_is_plain_exception_subclass(self):
        from src.infrastructure.errors import ApiError

        exc = InvalidFileTypeError(filename="evil.exe")
        assert isinstance(exc, Exception)
        assert not isinstance(exc, ApiError)

    def test_filename_preserved(self):
        exc = InvalidFileTypeError(filename="evil.exe")
        assert exc.filename == "evil.exe"
        assert "evil.exe" in str(exc)
