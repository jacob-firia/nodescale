# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""SQLAlchemy models for the tokenized log: node records, kept raw, and the dictionary.

Records are stored as the node sent them (``record``, decoded when read), keyed
by the node's device id (its MAC, the mesh's id) rather than a node, since
the mesh reads them before any node need exist. ``(device_id, ring_id,
seq)`` is unique, so a record read twice (a gateway restart, a retried read) is
kept once.
"""

from __future__ import annotations

from sqlalchemy import Float, Index, Integer, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database import Base


class NodeLogRecordModel(Base):
    """One record of a node's log ring."""

    __tablename__ = "node_log_records"
    __table_args__ = (
        UniqueConstraint("device_id", "ring_id", "seq", name="uq_node_log_records_place"),
        Index("ix_node_log_records_device_id", "device_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(String, nullable=False)
    ring_id: Mapped[int] = mapped_column(Integer, nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    record: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[int] = mapped_column(Integer, nullable=False)
    uptime_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    boot_epoch: Mapped[float | None] = mapped_column(Float, nullable=True)
    received_at: Mapped[float] = mapped_column(Float, nullable=False)
    lost_before: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class LogFormatModel(Base):
    """One format string of the dictionary, by source; append-only."""

    __tablename__ = "log_formats"
    __table_args__ = (UniqueConstraint("source", "fmt", name="uq_log_formats_source_fmt"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[int] = mapped_column(Integer, nullable=False)
    fmt: Mapped[str] = mapped_column(String, nullable=False)
    origin: Mapped[str] = mapped_column(String, nullable=False)
