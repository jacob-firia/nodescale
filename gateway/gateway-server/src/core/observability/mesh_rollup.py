# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The core's idea of one per-node mesh rollup window.

Lives here rather than beside the SQLAlchemy model for the same reason
``DeviceNote`` does: the port that reads and writes rollups is a core concept,
and a port whose signatures name an infrastructure type drags persistence into
every module that mentions one.

A rollup is a *closed window*, not a sample. Every count on it is a delta over
``bucket_start``..``bucket_end``, which is what lets a node that was perfect for
a month and dead for the last ten minutes read as dead.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime  # noqa: TC003


@dataclass(frozen=True, slots=True)
class MeshRollup:
    """One node's mesh reliability over one flush window, detached from any session."""

    #: Node id where the node is commissioned, else its MAC.
    node_id: str

    #: The mesh (its radio's id) the node was polled on when the window closed.
    mesh: str

    bucket_start: datetime
    bucket_end: datetime

    polls: int
    responses: int

    #: ``None`` when the node was not polled in this window. Zero would read as
    #: a total outage rather than a silence, and the two need different answers.
    success_pct: float | None = None

    #: RSSI as percent. Avg and worst travel together and are only meaningful
    #: alongside ``rssi_samples`` — one sample cannot describe a spread.
    rssi_avg_pct: int | None = None
    rssi_worst_pct: int | None = None
    rssi_samples: int = 0

    #: Poll-count-weighted means of the per-window percentiles. An average of
    #: percentiles, not a percentile: the raw samples are gone by flush time.
    latency_p50_ms: float | None = None
    latency_p95_ms: float | None = None
