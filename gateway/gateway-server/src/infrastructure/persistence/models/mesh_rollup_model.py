# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""SQLAlchemy model for per-node mesh rollups.

One row per node per flush interval (ten minutes). This is the half of the mesh
trend history that survives a restart: the fine per-node detail lives in
``PerformanceMonitor``'s in-memory ring, which holds ~16 hours and dies with the
process.

The bounds are the window's real edges rather than floored wall-clock buckets —
the flush loop drifts forward, and against fixed boundaries an accumulated drift
would eventually skip one and draw a gap band where nothing was missing. With real
bounds, a gap is the distance between one row's end and the next row's start, and
rows still line up across nodes because all of a flush's rows share the same bounds.

One batched write per flush, never one per poll: the gateway runs off an SD card,
and a hundred-node site at one row per node per ten minutes, pruned to seven days,
stays at a few megabytes. There is no foreign key to ``nodes``: a node that
never commissioned has no node row and is keyed by its MAC, and its history is
the one most likely to explain what went wrong. RSSI is kept as three percent
columns because an average alone hides the bad minute inside a good ten;
``rssi_samples`` says how many samples the spread is over.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database import Base


class MeshRollupModel(Base):
    """One node's mesh reliability over one flush window."""

    __tablename__ = "mesh_rollups"
    __table_args__ = (
        UniqueConstraint("node_id", "bucket_start", name="uq_mesh_rollups_node_bucket"),
        Index("ix_mesh_rollups_bucket_start", "bucket_start"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    #: Node id where the node is commissioned, else its MAC. Deliberately not
    #: a foreign key: an uncommissioned node's reliability history is the case
    #: most likely to be worth reading later.
    node_id: Mapped[str] = mapped_column(String, nullable=False)

    #: The mesh (its radio's id) the node was polled on when the window closed.
    mesh: Mapped[str] = mapped_column(String, nullable=False, server_default="subghz")

    bucket_start: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    bucket_end: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    polls: Mapped[int] = mapped_column(Integer, nullable=False)
    responses: Mapped[int] = mapped_column(Integer, nullable=False)

    #: Null when the node was not polled in this window — suppressed, or
    #: expected-down. Zero would read as a total outage instead of a silence.
    success_pct: Mapped[float | None] = mapped_column(Float, nullable=True)

    #: RSSI as percent, the unit the map overlay and reliability rows show.
    #: Avg and worst together, because an average alone hides the bad minute
    #: inside a good ten; ``rssi_samples`` is what makes the pair readable,
    #: since a spread measured across one sample is not a spread.
    rssi_avg_pct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rssi_worst_pct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rssi_samples: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    #: Poll-count-weighted means of the per-window percentiles, not percentiles
    #: of the window — the raw latency samples are cleared on every 60 s flush,
    #: so a true ten-minute percentile is not recoverable by the time this is
    #: written.
    latency_p50_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    latency_p95_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
