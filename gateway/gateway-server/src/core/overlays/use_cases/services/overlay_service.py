# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Overlay business logic service."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Optional

from sqlalchemy.orm import Session

from src.core.overlays.constants import ALLOWED_EXTENSIONS, CONTENT_TYPES
from src.core.overlays.exceptions import InvalidFileTypeError, OverlayNotFoundError
from src.infrastructure.persistence.models.overlay_model import OverlayModel


class OverlayService:
    """Service for overlay management operations.

    The image bytes live in the overlay row itself, so every operation is a
    single database transaction — there is no companion file on disk that
    could go missing or outlive the row.
    """

    def __init__(self, db: Session):
        """Initialize service with database session.

        Args:
            db: SQLAlchemy database session
        """
        self.db = db

    def validate_file_type(self, filename: str) -> None:
        """Validate file has allowed extension.

        Args:
            filename: Name of the file to validate

        Raises:
            InvalidFileTypeError: If file extension is not allowed
        """
        if not filename.lower().endswith(ALLOWED_EXTENSIONS):
            raise InvalidFileTypeError(filename)

    def get_overlay(self) -> Optional[OverlayModel]:
        """Get the current overlay.

        Business rule: Only one overlay exists at a time.

        Returns:
            OverlayModel if exists, None otherwise
        """
        return self.db.query(OverlayModel).first()

    def create_overlay(
        self,
        file_content: bytes,
        filename: str,
        opacity: float,
        rotation: float,
        position_x1: float,
        position_y1: float,
        position_x2: float,
        position_y2: float,
    ) -> OverlayModel:
        """Create new overlay, replacing existing one.

        Business rule: Only one overlay exists at a time.
        New upload deletes the old overlay in the same transaction.

        Args:
            file_content: Uploaded file bytes
            filename: Original filename
            opacity: Overlay opacity (0.0-1.0)
            rotation: Overlay rotation in degrees
            position_x1: Top-left X coordinate
            position_y1: Top-left Y coordinate
            position_x2: Bottom-right X coordinate
            position_y2: Bottom-right Y coordinate

        Returns:
            Created OverlayModel
        """
        # Validate file type
        self.validate_file_type(filename)

        # Delete existing overlay if present
        existing = self.get_overlay()
        if existing:
            self.db.delete(existing)

        # Create database record with the image stored in the row
        overlay = OverlayModel(
            filename=filename,
            content_type=CONTENT_TYPES[Path(filename.lower()).suffix],
            image=file_content,
            opacity=opacity,
            rotation=rotation,
            position_x1=position_x1,
            position_y1=position_y1,
            position_x2=position_x2,
            position_y2=position_y2,
            created_at=datetime.now(UTC),
        )
        self.db.add(overlay)
        self.db.commit()

        return overlay

    def update_overlay(
        self,
        opacity: Optional[float] = None,
        rotation: Optional[float] = None,
        bounds: Optional[dict[str, Any]] = None,
    ) -> tuple[OverlayModel, list[str]]:
        """Update overlay parameters.

        Args:
            opacity: New opacity value
            rotation: New rotation value
            bounds: New bounds dict with x1, y1, x2, y2

        Returns:
            Tuple of (updated OverlayModel, list of updated field names)

        Raises:
            OverlayNotFoundError: If no overlay exists
        """
        overlay = self.get_overlay()
        if not overlay:
            raise OverlayNotFoundError()

        updated_fields = []

        if opacity is not None:
            overlay.opacity = opacity
            updated_fields.append("opacity")

        if rotation is not None:
            overlay.rotation = rotation
            updated_fields.append("rotation")

        if bounds is not None:
            if "x1" in bounds:
                overlay.position_x1 = bounds["x1"]
            if "y1" in bounds:
                overlay.position_y1 = bounds["y1"]
            if "x2" in bounds:
                overlay.position_x2 = bounds["x2"]
            if "y2" in bounds:
                overlay.position_y2 = bounds["y2"]
            updated_fields.append("bounds")

        self.db.commit()
        return overlay, updated_fields

    def delete_overlay(self) -> None:
        """Delete the current overlay.

        Raises:
            OverlayNotFoundError: If no overlay exists
        """
        overlay = self.get_overlay()
        if not overlay:
            raise OverlayNotFoundError()

        self.db.delete(overlay)
        self.db.commit()
