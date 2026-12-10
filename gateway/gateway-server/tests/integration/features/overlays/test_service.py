# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for OverlayService."""

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.overlays.exceptions import (
    InvalidFileTypeError,
    OverlayNotFoundError,
)
from src.core.overlays.use_cases.services.overlay_service import OverlayService
from src.infrastructure.persistence.models.overlay_model import OverlayModel


@pytest.fixture
def mock_db() -> Any:
    """Create mock database session."""
    return MagicMock()


@pytest.fixture
def service(mock_db: Any) -> Any:
    """Create OverlayService with mock DB."""
    return OverlayService(db=mock_db)


class TestValidateFileType:
    """Test validate_file_type method."""

    def test_valid_png(self, service: Any) -> None:
        """Valid PNG file passes validation."""
        service.validate_file_type("image.png")  # Should not raise

    def test_valid_jpg(self, service: Any) -> None:
        """Valid JPG file passes validation."""
        service.validate_file_type("image.jpg")  # Should not raise

    def test_valid_jpeg(self, service: Any) -> None:
        """Valid JPEG file passes validation."""
        service.validate_file_type("image.jpeg")  # Should not raise

    def test_valid_gif(self, service: Any) -> None:
        """Valid GIF file passes validation."""
        service.validate_file_type("image.gif")  # Should not raise

    def test_invalid_exe(self, service: Any) -> None:
        """Invalid EXE file raises exception."""
        with pytest.raises(InvalidFileTypeError):
            service.validate_file_type("malware.exe")

    def test_case_insensitive(self, service: Any) -> None:
        """File extension check is case-insensitive."""
        service.validate_file_type("IMAGE.PNG")  # Should not raise


class TestCreateOverlay:
    """Test create_overlay method."""

    def test_stores_the_image_bytes_in_the_row(self, service: Any, mock_db: Any) -> None:
        """The uploaded bytes are written to the row, not to a file on disk."""
        mock_db.query.return_value.first.return_value = None

        overlay = service.create_overlay(
            file_content=b"fake image data",
            filename="site-plan.png",
            opacity=0.5,
            rotation=90.0,
            position_x1=0.0,
            position_y1=0.0,
            position_x2=1.0,
            position_y2=1.0,
        )

        assert overlay.image == b"fake image data"
        assert overlay.filename == "site-plan.png"
        assert overlay.content_type == "image/png"
        mock_db.add.assert_called_once_with(overlay)
        mock_db.commit.assert_called_once()

    def test_replaces_the_existing_overlay(self, service: Any, mock_db: Any) -> None:
        """Only one overlay exists, so an upload deletes the previous row."""
        existing = OverlayModel(id=1, filename="old.png", image=b"old")
        mock_db.query.return_value.first.return_value = existing

        service.create_overlay(
            file_content=b"new",
            filename="new.png",
            opacity=1.0,
            rotation=0.0,
            position_x1=0.0,
            position_y1=0.0,
            position_x2=1.0,
            position_y2=1.0,
        )

        mock_db.delete.assert_called_once_with(existing)

    def test_rejects_a_disallowed_extension(self, service: Any, mock_db: Any) -> None:
        """A rejected upload writes nothing, so the stored overlay survives."""
        with pytest.raises(InvalidFileTypeError):
            service.create_overlay(
                file_content=b"payload",
                filename="malware.exe",
                opacity=1.0,
                rotation=0.0,
                position_x1=0.0,
                position_y1=0.0,
                position_x2=1.0,
                position_y2=1.0,
            )

        mock_db.add.assert_not_called()
        mock_db.delete.assert_not_called()
        mock_db.commit.assert_not_called()


class TestGetOverlay:
    """Test get_overlay method."""

    def test_returns_overlay_when_exists(self, service: Any, mock_db: Any) -> None:
        """Returns overlay when one exists."""
        mock_overlay = OverlayModel(id=1, filename="site-plan.png", image=b"data")
        mock_db.query.return_value.first.return_value = mock_overlay

        result = service.get_overlay()

        assert result == mock_overlay

    def test_returns_none_when_empty(self, service: Any, mock_db: Any) -> None:
        """Returns None when no overlay exists."""
        mock_db.query.return_value.first.return_value = None

        result = service.get_overlay()

        assert result is None


class TestUpdateOverlay:
    """Test update_overlay method."""

    def test_updates_opacity(self, service: Any, mock_db: Any) -> None:
        """Opacity is updated and returned in fields list."""
        mock_overlay = OverlayModel(id=1, opacity=1.0)
        mock_db.query.return_value.first.return_value = mock_overlay

        overlay, fields = service.update_overlay(opacity=0.5)

        assert overlay.opacity == 0.5
        assert "opacity" in fields

    def test_raises_when_not_found(self, service: Any, mock_db: Any) -> None:
        """Raises OverlayNotFoundError when no overlay exists."""
        mock_db.query.return_value.first.return_value = None

        with pytest.raises(OverlayNotFoundError):
            service.update_overlay(opacity=0.5)


class TestDeleteOverlay:
    """Test delete_overlay method."""

    def test_deletes_the_row(self, service: Any, mock_db: Any) -> None:
        """Deleting the row deletes the image with it — there is no second step.

        The image bytes live in the row, so one delete removes the whole
        overlay. Nothing on disk can outlive it.
        """
        mock_overlay = OverlayModel(id=1, filename="site-plan.png", image=b"data")
        mock_db.query.return_value.first.return_value = mock_overlay

        service.delete_overlay()

        mock_db.delete.assert_called_once_with(mock_overlay)
        mock_db.commit.assert_called_once()

    def test_raises_when_not_found(self, service: Any, mock_db: Any) -> None:
        """Raises OverlayNotFoundError when no overlay exists."""
        mock_db.query.return_value.first.return_value = None

        with pytest.raises(OverlayNotFoundError):
            service.delete_overlay()
