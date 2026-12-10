# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Database model for multicast FOTA campaigns.

One row per campaign: the operator's intent, the sender's position, and the
progress history behind the stop decision. Per-node state is not stored; it is
re-derived from each node's polled ``fwMainPct`` / ``fwMainSta`` / ``fwMainArm``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database import Base


class MfotaSession(Base):
    __tablename__ = "mfota_sessions"

    campaign_id: Mapped[str] = mapped_column(String, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    created_by: Mapped[str] = mapped_column(String, nullable=False)

    # Intent
    processor: Mapped[str] = mapped_column(String, nullable=False)
    version: Mapped[str] = mapped_column(String, nullable=False)
    image_id: Mapped[int] = mapped_column(Integer, nullable=False)
    image_size: Mapped[int] = mapped_column(Integer, nullable=False)
    frag_size: Mapped[int] = mapped_column(Integer, nullable=False)
    frag_count: Mapped[int] = mapped_column(Integer, nullable=False)
    packets_per_pass: Mapped[int] = mapped_column(Integer, nullable=False)
    rate_pps: Mapped[float] = mapped_column(Float, nullable=False)
    parity: Mapped[bool] = mapped_column(Boolean, nullable=False)
    node_ids: Mapped[list[Any]] = mapped_column(JSON, nullable=False)

    # State
    status: Mapped[str] = mapped_column(String, nullable=False)
    pause_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    pause_detail: Mapped[str | None] = mapped_column(String, nullable=True)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    pass_number: Mapped[int] = mapped_column(Integer, nullable=False)
    next_packet: Mapped[int] = mapped_column(Integer, nullable=False)
    packets_sent: Mapped[int] = mapped_column(Integer, nullable=False)
    baseline_poll_success: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Progress history
    pass_start_pct: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    last_pass_gainers: Mapped[list[Any]] = mapped_column(JSON, nullable=False)
    passes: Mapped[list[Any]] = mapped_column(JSON, nullable=False)
    curve: Mapped[list[Any]] = mapped_column(JSON, nullable=False)
    curve_interval_s: Mapped[float] = mapped_column(Float, nullable=False)

    # The mesh it sends on; every campaign before a second mesh was on subghz.
    mesh_id: Mapped[str] = mapped_column(String, nullable=False, server_default="subghz")
