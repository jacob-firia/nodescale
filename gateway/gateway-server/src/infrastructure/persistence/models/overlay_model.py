# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Overlay database model."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database import Base


class OverlayModel(Base):
    """Site-plan overlay image, stored whole in the row.

    Business rule: Only one overlay can exist at a time.
    New uploads replace the existing overlay.

    The image bytes live in the row rather than on disk so the overlay is a
    single artifact: one transaction covers create/replace/delete, and the
    image survives container recreation because the database file does. The
    frontend caps uploads at 5MB, so the blob stays small enough for SQLite
    to serve comfortably.
    """

    __tablename__ = "overlays"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    filename: Mapped[str] = mapped_column(String, nullable=False)
    content_type: Mapped[str] = mapped_column(String, nullable=False)
    image: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    opacity: Mapped[float] = mapped_column(Float, default=1.0)
    rotation: Mapped[float] = mapped_column(Float, default=0)
    position_x1: Mapped[float | None] = mapped_column(Float)
    position_y1: Mapped[float | None] = mapped_column(Float)
    position_x2: Mapped[float | None] = mapped_column(Float)
    position_y2: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)
