# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""SQLAlchemy model for asset-tag settings.

Singleton row (id=1). Stores gateway-wide settings for the asset-tag
RSSI threshold and the tag-control rule-engine timers.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, Integer
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database import Base


class AssetTagSettingsModel(Base):
    """Asset-tag settings database model.

    Singleton: a single row per database (id=1). The row is created on
    first read via ``get_or_create_default()``.
    """

    __tablename__ = "asset_tag_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)

    # Read-time RSSI filter (dBm). Observations weaker than this are
    # excluded from every asset-tag read endpoint.
    gw_rssi_threshold_dbm: Mapped[float] = mapped_column(Float, default=-60.0, nullable=False)

    # Tag-control rule-engine settings
    tag_control_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, server_default="1")
    activation_dwell_sec: Mapped[int] = mapped_column(Integer, default=45, nullable=False, server_default="45")
    clearout_grace_sec: Mapped[int] = mapped_column(Integer, default=90, nullable=False, server_default="90")
    identify_lamp_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, server_default="1")

    # Audit timestamps
    created_at: Mapped[datetime | None] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )
