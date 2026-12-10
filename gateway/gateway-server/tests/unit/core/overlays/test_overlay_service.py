# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for OverlayService — pure operations mocked at the DB boundary."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest

from src.core.overlays.exceptions.overlay_exceptions import (
    InvalidFileTypeError,
    OverlayNotFoundError,
)
from src.core.overlays.use_cases.services.overlay_service import OverlayService
from src.infrastructure.persistence.models.overlay_model import OverlayModel

pytestmark = pytest.mark.unit


def _make_db() -> MagicMock:
    """Return a fresh MagicMock standing in for a SQLAlchemy Session."""
    return MagicMock()


def _make_overlay(**kwargs: object) -> MagicMock:
    """Return a MagicMock that stands in for an OverlayModel row.

    SQLAlchemy's instrumented attributes make it impossible to instantiate an
    ORM model in isolation (without a bound session / mapper init).  A
    MagicMock with explicit attribute values is the cleanest unit-test
    substitute — it satisfies attribute access without touching the DB.
    """
    overlay = MagicMock(spec=OverlayModel)
    overlay.id = kwargs.get("id", 1)
    overlay.filename = kwargs.get("filename", "site.png")
    overlay.content_type = kwargs.get("content_type", "image/png")
    overlay.image = kwargs.get("image", b"fake image data")
    overlay.opacity = kwargs.get("opacity", 1.0)
    overlay.rotation = kwargs.get("rotation", 0.0)
    overlay.position_x1 = kwargs.get("position_x1", 0.0)
    overlay.position_y1 = kwargs.get("position_y1", 0.0)
    overlay.position_x2 = kwargs.get("position_x2", 1.0)
    overlay.position_y2 = kwargs.get("position_y2", 1.0)
    overlay.created_at = kwargs.get("created_at", datetime(2024, 1, 1, tzinfo=UTC))
    return overlay


# ---------------------------------------------------------------------------
# validate_file_type
# ---------------------------------------------------------------------------


class TestValidateFileType:
    """OverlayService.validate_file_type pure validation."""

    def test_png_is_allowed(self) -> None:
        """PNG extension passes validation without raising."""
        svc = OverlayService(db=_make_db())
        svc.validate_file_type("map.png")  # must not raise

    def test_jpg_is_allowed(self) -> None:
        svc = OverlayService(db=_make_db())
        svc.validate_file_type("photo.jpg")

    def test_jpeg_is_allowed(self) -> None:
        svc = OverlayService(db=_make_db())
        svc.validate_file_type("image.jpeg")

    def test_gif_is_allowed(self) -> None:
        svc = OverlayService(db=_make_db())
        svc.validate_file_type("anim.gif")

    def test_uppercase_extension_is_allowed(self) -> None:
        """Extension check is case-insensitive."""
        svc = OverlayService(db=_make_db())
        svc.validate_file_type("MAP.PNG")

    def test_mixed_case_extension_is_allowed(self) -> None:
        svc = OverlayService(db=_make_db())
        svc.validate_file_type("photo.Jpg")

    def test_invalid_extension_raises(self) -> None:
        """Non-image extension raises InvalidFileTypeError."""
        svc = OverlayService(db=_make_db())
        with pytest.raises(InvalidFileTypeError):
            svc.validate_file_type("virus.exe")

    def test_pdf_raises(self) -> None:
        svc = OverlayService(db=_make_db())
        with pytest.raises(InvalidFileTypeError):
            svc.validate_file_type("document.pdf")

    def test_no_extension_raises(self) -> None:
        svc = OverlayService(db=_make_db())
        with pytest.raises(InvalidFileTypeError):
            svc.validate_file_type("noextension")

    def test_invalid_error_contains_filename(self) -> None:
        """The InvalidFileTypeError carries the offending filename as a plain attribute.

        InvalidFileTypeError is a plain Exception subclass with a
        .filename attribute (no .detail/.status/.title — those live on the
        FastAPI handler in src/infrastructure/errors/handler_registrations.py).
        """
        svc = OverlayService(db=_make_db())
        with pytest.raises(InvalidFileTypeError) as exc_info:
            svc.validate_file_type("bad_file.bmp")
        assert exc_info.value.filename == "bad_file.bmp"
        assert "bad_file.bmp" in str(exc_info.value)


# ---------------------------------------------------------------------------
# get_overlay
# ---------------------------------------------------------------------------


class TestGetOverlay:
    """OverlayService.get_overlay — single-overlay business rule."""

    def test_returns_none_when_no_overlay(self) -> None:
        """Returns None when the DB query finds nothing."""
        db = _make_db()
        db.query.return_value.first.return_value = None
        svc = OverlayService(db=db)
        assert svc.get_overlay() is None

    def test_returns_overlay_when_present(self) -> None:
        """Returns the OverlayModel when the DB query finds one."""
        overlay = _make_overlay()
        db = _make_db()
        db.query.return_value.first.return_value = overlay
        svc = OverlayService(db=db)
        result = svc.get_overlay()
        assert result is overlay

    def test_queries_overlay_model_table(self) -> None:
        """The service queries the OverlayModel table (not some other model)."""
        db = _make_db()
        db.query.return_value.first.return_value = None
        svc = OverlayService(db=db)
        svc.get_overlay()
        db.query.assert_called_once_with(OverlayModel)


# ---------------------------------------------------------------------------
# create_overlay
# ---------------------------------------------------------------------------


class TestCreateOverlay:
    """OverlayService.create_overlay — full creation flow."""

    def test_raises_for_invalid_file_type(self) -> None:
        """InvalidFileTypeError is raised before any DB work."""
        db = _make_db()
        db.query.return_value.first.return_value = None
        svc = OverlayService(db=db)
        with pytest.raises(InvalidFileTypeError):
            svc.create_overlay(
                file_content=b"data",
                filename="bad.exe",
                opacity=1.0,
                rotation=0.0,
                position_x1=0.0,
                position_y1=0.0,
                position_x2=1.0,
                position_y2=1.0,
            )
        db.add.assert_not_called()

    def test_deletes_existing_overlay_before_creating(self) -> None:
        """Existing overlay row is removed before the new one is created."""
        existing = _make_overlay()
        db = _make_db()
        db.query.return_value.first.return_value = existing
        svc = OverlayService(db=db)

        svc.create_overlay(
            file_content=b"new image",
            filename="new.png",
            opacity=0.5,
            rotation=90.0,
            position_x1=0.1,
            position_y1=0.2,
            position_x2=0.9,
            position_y2=0.8,
        )

        db.delete.assert_called_once_with(existing)

    def test_commits_and_returns_model(self) -> None:
        """DB commit is called and an OverlayModel is returned."""
        db = _make_db()
        db.query.return_value.first.return_value = None
        svc = OverlayService(db=db)

        result = svc.create_overlay(
            file_content=b"img",
            filename="site.png",
            opacity=1.0,
            rotation=0.0,
            position_x1=0.0,
            position_y1=0.0,
            position_x2=1.0,
            position_y2=1.0,
        )

        db.add.assert_called_once()
        db.commit.assert_called()
        assert isinstance(result, OverlayModel)

    def test_image_bytes_stored_on_model(self) -> None:
        """The uploaded bytes land in the row, not on disk."""
        db = _make_db()
        db.query.return_value.first.return_value = None
        svc = OverlayService(db=db)

        result = svc.create_overlay(
            file_content=b"pixel data",
            filename="map.png",
            opacity=1.0,
            rotation=0.0,
            position_x1=0.0,
            position_y1=0.0,
            position_x2=1.0,
            position_y2=1.0,
        )

        assert result.image == b"pixel data"
        assert result.filename == "map.png"
        assert result.content_type == "image/png"

    def test_content_type_follows_extension(self) -> None:
        """Each allowed extension maps to its MIME type, case-insensitively."""
        db = _make_db()
        db.query.return_value.first.return_value = None
        svc = OverlayService(db=db)

        cases = {
            "a.png": "image/png",
            "b.jpg": "image/jpeg",
            "c.JPEG": "image/jpeg",
            "d.gif": "image/gif",
        }
        for filename, expected in cases.items():
            result = svc.create_overlay(
                file_content=b"x",
                filename=filename,
                opacity=1.0,
                rotation=0.0,
                position_x1=0.0,
                position_y1=0.0,
                position_x2=1.0,
                position_y2=1.0,
            )
            assert result.content_type == expected

    def test_overlay_parameters_stored_on_model(self) -> None:
        """opacity, rotation, and bounds are stored on the returned model."""
        db = _make_db()
        db.query.return_value.first.return_value = None
        svc = OverlayService(db=db)

        result = svc.create_overlay(
            file_content=b"x",
            filename="a.png",
            opacity=0.75,
            rotation=30.0,
            position_x1=0.1,
            position_y1=0.2,
            position_x2=0.8,
            position_y2=0.9,
        )

        assert result.opacity == 0.75
        assert result.rotation == 30.0
        assert result.position_x1 == 0.1
        assert result.position_y1 == 0.2
        assert result.position_x2 == 0.8
        assert result.position_y2 == 0.9


# ---------------------------------------------------------------------------
# update_overlay
# ---------------------------------------------------------------------------


class TestUpdateOverlay:
    """OverlayService.update_overlay — partial update flow."""

    def test_raises_when_no_overlay(self) -> None:
        """OverlayNotFoundError raised when no overlay exists."""
        db = _make_db()
        db.query.return_value.first.return_value = None
        svc = OverlayService(db=db)
        with pytest.raises(OverlayNotFoundError):
            svc.update_overlay(opacity=0.5)

    def test_updates_opacity(self) -> None:
        """opacity field is updated and returned in updated_fields."""
        overlay = _make_overlay(opacity=1.0)
        db = _make_db()
        db.query.return_value.first.return_value = overlay
        svc = OverlayService(db=db)

        result_overlay, updated_fields = svc.update_overlay(opacity=0.5)
        assert result_overlay.opacity == 0.5
        assert "opacity" in updated_fields

    def test_updates_rotation(self) -> None:
        """rotation field is updated and returned in updated_fields."""
        overlay = _make_overlay(rotation=0.0)
        db = _make_db()
        db.query.return_value.first.return_value = overlay
        svc = OverlayService(db=db)

        result_overlay, updated_fields = svc.update_overlay(rotation=180.0)
        assert result_overlay.rotation == 180.0
        assert "rotation" in updated_fields

    def test_updates_bounds(self) -> None:
        """bounds dict updates the four position fields."""
        overlay = _make_overlay(
            position_x1=0.0,
            position_y1=0.0,
            position_x2=1.0,
            position_y2=1.0,
        )
        db = _make_db()
        db.query.return_value.first.return_value = overlay
        svc = OverlayService(db=db)

        bounds = {"x1": 0.1, "y1": 0.2, "x2": 0.8, "y2": 0.9}
        result_overlay, updated_fields = svc.update_overlay(bounds=bounds)
        assert result_overlay.position_x1 == 0.1
        assert result_overlay.position_y1 == 0.2
        assert result_overlay.position_x2 == 0.8
        assert result_overlay.position_y2 == 0.9
        assert "bounds" in updated_fields

    def test_partial_bounds_update(self) -> None:
        """Bounds keys that are absent leave the corresponding positions unchanged."""
        overlay = _make_overlay(
            position_x1=0.0,
            position_y1=0.0,
            position_x2=1.0,
            position_y2=1.0,
        )
        db = _make_db()
        db.query.return_value.first.return_value = overlay
        svc = OverlayService(db=db)

        # Only update x1 and y1
        svc.update_overlay(bounds={"x1": 0.5, "y1": 0.5})
        assert overlay.position_x1 == 0.5
        assert overlay.position_y1 == 0.5
        assert overlay.position_x2 == 1.0  # unchanged
        assert overlay.position_y2 == 1.0  # unchanged

    def test_no_args_returns_empty_updated_fields(self) -> None:
        """Calling update with no arguments produces an empty updated_fields list."""
        overlay = _make_overlay()
        db = _make_db()
        db.query.return_value.first.return_value = overlay
        svc = OverlayService(db=db)

        _, updated_fields = svc.update_overlay()
        assert updated_fields == []

    def test_commit_called_after_update(self) -> None:
        """DB commit is called once after any successful update."""
        overlay = _make_overlay()
        db = _make_db()
        db.query.return_value.first.return_value = overlay
        svc = OverlayService(db=db)

        svc.update_overlay(opacity=0.3)
        db.commit.assert_called_once()

    def test_multiple_fields_updated_together(self) -> None:
        """opacity and rotation can be updated in the same call."""
        overlay = _make_overlay(opacity=1.0, rotation=0.0)
        db = _make_db()
        db.query.return_value.first.return_value = overlay
        svc = OverlayService(db=db)

        _, updated_fields = svc.update_overlay(opacity=0.6, rotation=45.0)
        assert "opacity" in updated_fields
        assert "rotation" in updated_fields
        assert overlay.opacity == 0.6
        assert overlay.rotation == 45.0


# ---------------------------------------------------------------------------
# delete_overlay
# ---------------------------------------------------------------------------


class TestDeleteOverlay:
    """OverlayService.delete_overlay — delete flow."""

    def test_raises_when_no_overlay(self) -> None:
        """OverlayNotFoundError raised when no overlay exists."""
        db = _make_db()
        db.query.return_value.first.return_value = None
        svc = OverlayService(db=db)
        with pytest.raises(OverlayNotFoundError):
            svc.delete_overlay()

    def test_deletes_db_row(self) -> None:
        """The DB row is deleted and the transaction committed."""
        overlay = _make_overlay()
        db = _make_db()
        db.query.return_value.first.return_value = overlay
        svc = OverlayService(db=db)

        svc.delete_overlay()

        db.delete.assert_called_once_with(overlay)
        db.commit.assert_called_once()
