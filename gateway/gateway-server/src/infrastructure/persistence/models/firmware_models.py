# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Database models for firmware update management.

Stores rollout intent and per-batch completion state. Per-task progress
is tracked in memory only and rebuilt from device polling on restart.
Stage *approvals* are intent, not progress — they leave no trace on any
device, so they are persisted (``approved_stage``) and bound the stage a
rebuild may resume at.

A FirmwareRollout coordinates multiple FirmwareUpdateBatch rows — one
batch per processor per device — for multi-processor staged rollouts.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.infrastructure.database import Base


class FirmwareRollout(Base):
    """Firmware rollout — coordinates multi-processor updates across nodes.

    One rollout can manage multiple batches (one per processor per device).
    Supports staged rollouts with configurable percentages and auto-advance.
    """

    __tablename__ = "firmware_rollouts"

    # Identity and metadata
    rollout_id: Mapped[str] = mapped_column(String, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_by: Mapped[str] = mapped_column(String, nullable=False)

    # Rollout configuration
    node_ids: Mapped[list[Any]] = mapped_column(JSON, nullable=False)  # Array of node IDs
    firmware_targets: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False
    )  # Dict: {"main": "1.2.3", "coproc": "2.0.1"}
    stage_percentages: Mapped[list[Any]] = mapped_column(JSON, nullable=False)  # Array: [5, 25, 100]
    auto_advance_stages: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    auto_pause_threshold: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 0-100 percentage
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # null = immediate start
    trigger_timeout_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    stall_timeout_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=1800)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    max_concurrent: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    soak_time_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    min_success_rate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    arm_timeout_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=600)

    # Status tracking
    status: Mapped[str] = mapped_column(
        String,
        nullable=False,
        default="active",
    )
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Device outcomes, written once when the rollout finalizes. The row is kept
    # rather than deleted so a finished rollout survives the next restart, and
    # these are what let it say whether it worked — status alone cannot.
    # Null for a rollout that has not finalized yet.
    devices_completed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    devices_failed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # What the rollout did to each device, written at finalization in the shape
    # GET /rollouts/{id}/devices answers with (rollout_api_methods'
    # final_device_results): which device failed, and why, outlives the run.
    device_results: Mapped[list[Any] | None] = mapped_column(JSON, nullable=True)

    # Highest stage index this rollout is authorized to run. Creating a rollout
    # authorizes stage 0; every later stage is authorized by an operator
    # approval or an auto-advance decision, each of which persists it here.
    # Progress is rebuilt from device state on restart, but an approval cannot
    # be re-derived from anything — without this the rebuild resumes at the
    # first stage with non-terminal devices, which for a rollout holding after
    # a completed canary is the stage the gate is holding *back*.
    approved_stage: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    # Per-stage timing, one entry per stage in stripped-stage order:
    # {"started_at", "approved_at", "completed_at", "soak_until"}, ISO or null.
    # Device progress is re-derived on restart, but *when* a stage finished is
    # not recoverable from the fleet — and the approval hold is measured from
    # it, so without this a restart silently restarts the clock on a hold (and
    # on any soak window).
    stage_timestamps: Mapped[list[Any] | None] = mapped_column(JSON, nullable=True)

    # Relationships
    batches = relationship("FirmwareUpdateBatch", back_populates="rollout")

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'active', 'paused', 'completed', 'failed', 'cancelled')",
            name="check_rollout_status",
        ),
    )


class FirmwareUpdateBatch(Base):
    """Firmware update batch — record of intent and completion summary.

    Persists node targets, processor + version, and final completion
    counts. Per-task progress is held in memory only. Optionally linked to
    a parent FirmwareRollout via rollout_id (nullable: a batch need not
    belong to a rollout)."""

    __tablename__ = "firmware_update_batches"

    # Intent (written once at creation)
    batch_id: Mapped[str] = mapped_column(String, primary_key=True)
    processor: Mapped[str] = mapped_column(String, nullable=False)  # "main" or "coproc"
    target_version: Mapped[str] = mapped_column(String, nullable=False)
    node_ids: Mapped[list[Any]] = mapped_column(JSON, nullable=False)  # Array of node IDs
    total_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    # Optional rollout association — nullable for a batch outside any rollout
    rollout_id: Mapped[str | None] = mapped_column(String, ForeignKey("firmware_rollouts.rollout_id"), nullable=True)

    # Final status (written once at completion)
    status: Mapped[str] = mapped_column(String, nullable=False)  # pending, in_progress, completed, cancelled, failed
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Summary counts (written once at completion, for historical record)
    completed_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    failed_count: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Relationships
    rollout = relationship("FirmwareRollout", back_populates="batches")
