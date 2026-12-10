# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""SQLAlchemy model for commissioned asset tags.

One row per commissioned tag. Detected-but-uncommissioned tags remain
ephemeral in the in-memory AssetTagRegistry -- this table is config-only
(~30 bytes per row, no sighting history).
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database import Base


class AssetTagModel(Base):
    """Commissioned asset-tag row.

    ``mac`` is the primary key and uses the exact string representation
    produced by ``src.core.shared.mac48.format_mac48`` (lowercase colon-
    separated hex, e.g. ``"00:11:22:33:44:55"``).  The list-endpoint join
    is a direct dict-key match -- no MAC format translation is performed.

    ``type`` is one of the values the product's packs declare
    (``PackRegistration.tag_types``). The table does not list them: the API
    parses a type through the ``AssetTagType`` vocabulary before it is
    written, and a pack that wants the database to refuse other values adds
    that constraint in its own migrations.
    """

    __tablename__ = "asset_tags"

    mac: Mapped[str] = mapped_column(String, primary_key=True)
    type: Mapped[str] = mapped_column(String, nullable=False)
    label: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(UTC),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )
