# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""SQLAlchemy models for nodes feature.

Models live in feature directories.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database import Base


class NodeModel(Base):
    """SQLAlchemy model for commissioned nodes."""

    __tablename__ = "nodes"
    node_id: Mapped[str] = mapped_column(String, primary_key=True)
    device_id: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    name: Mapped[str | None] = mapped_column(String, index=True)
    commissioned_at: Mapped[datetime | None] = mapped_column(DateTime)
    commissioned_by: Mapped[str | None] = mapped_column(String)
    is_detached: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Persisted NV device configuration (all RW_NV properties by feature set)
    # Structure: {"<feature set>": {"<property>": <value>, ...}, ...}
    nv_config: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    nv_config_updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # The firmware's own device-type declaration (node.featureMask), stored so
    # device role survives a gateway restart. NULL means the mask has never been
    # observed on this gateway, which is different from a device whose mask is
    # genuinely zero -- callers must treat NULL as "unknown", never as "no
    # features".
    feature_mask: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Calibration data (the 14 cal_* measurement columns plus calibrated_at /
    # calibrated_by) lives in a pack's own table, keyed by node_id, which
    # that pack writes and reads.


class AuditLogModel(Base):
    """SQLAlchemy model for system audit trail."""

    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    timestamp: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    user: Mapped[str | None] = mapped_column(String)
    action: Mapped[str | None] = mapped_column(String, index=True)
    target: Mapped[str | None] = mapped_column(String, index=True)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON)
