# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""SQLAlchemy model for the per-property sync table.

One row per (node, feature set, property). Replaces the single
``nodes.nv_config`` JSON blob, which conflated three different things:
what an operator asked for, what the device reported, and — because the
retry ladder lived only in memory — nothing at all about how long a value
had been failing to converge.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database import Base


class PropertySyncModel(Base):
    """Durable desired/reported/retry facts for one device property."""

    __tablename__ = "property_sync"

    node_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("nodes.node_id", ondelete="CASCADE"),
        primary_key=True,
    )
    feature_set: Mapped[str] = mapped_column(String, primary_key=True)
    prop: Mapped[str] = mapped_column(String, primary_key=True)

    # Values are JSON rather than a typed column because the mesh data model
    # spans ints, floats, bools, strings and byte-strings; the feature registry
    # is the schema, not this table.
    desired: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    reported: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    sync_status: Mapped[str | None] = mapped_column(String, nullable=True)

    # What the device last reported before the standing target was accepted —
    # the seed for the operator's Undo. JSON for the same reason as the values
    # above: it holds whatever the property holds.
    undo_value: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    # When the standing target was accepted, as a unix epoch. The age derived
    # from it is what makes a long-unconfirmed write visible, so it has to
    # outlive the process that first queued it.
    queued_at: Mapped[float | None] = mapped_column(Float, nullable=True)

    source_kind: Mapped[str | None] = mapped_column(String, nullable=True)
    source_subsystem: Mapped[str | None] = mapped_column(String, nullable=True)

    # True when the desired value was seeded from the device's own report
    # rather than set by an operator (NV auto-capture).
    auto_captured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
