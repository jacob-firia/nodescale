# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Overlay feature dependencies for FastAPI."""

from fastapi import Depends
from sqlalchemy.orm import Session

from src.core.overlays.use_cases.services.overlay_service import OverlayService
from src.infrastructure.database import get_db


def get_overlay_service(db: Session = Depends(get_db)) -> OverlayService:
    """Get OverlayService instance with database session.

    Args:
        db: Database session from core dependency

    Returns:
        Configured OverlayService instance
    """
    return OverlayService(db)
