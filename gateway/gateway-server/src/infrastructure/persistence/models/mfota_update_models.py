# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Database model for multicast updates.

One row per update: what it installs, its steps (each one's campaign, staged
nodes and applies), and each node's result once it has one. Per-node progress
within a step is not stored; it is re-derived from the nodes' polled words.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database import Base


class MfotaUpdateRow(Base):
    __tablename__ = "mfota_updates"

    update_id: Mapped[str] = mapped_column(String, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    created_by: Mapped[str] = mapped_column(String, nullable=False)
    mesh_id: Mapped[str] = mapped_column(String, nullable=False)
    node_ids: Mapped[list[Any]] = mapped_column(JSON, nullable=False)
    steps: Mapped[list[Any]] = mapped_column(JSON, nullable=False)

    status: Mapped[str] = mapped_column(String, nullable=False)
    pause_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    pause_detail: Mapped[str | None] = mapped_column(String, nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    results: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
