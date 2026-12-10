# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Observability Pydantic schemas."""

from datetime import datetime
from typing import Any

from pydantic import Field, model_validator

from src.core.shared.schemas.camel_model import CamelModel


class TrafficLogEntry(CamelModel):
    """Single CoAP traffic log entry (JSONL format).

    Only required fields are defined. All other fields from the log
    (args, response, payload_size, latency_ms, etc.) are passed through
    automatically without needing to be defined here.
    """

    ts: datetime
    type: str
    uri: str

    class Config:
        extra = "allow"

    @model_validator(mode="before")
    @classmethod
    def _bytes_as_hex(cls, data: Any) -> Any:
        """RPC arguments and decoded responses may hold raw bytes, which JSON cannot carry:
        each becomes its hex string, at any depth, so an entry always serializes."""
        return _hex_bytes(data)


def _hex_bytes(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    if isinstance(value, dict):
        return {k: _hex_bytes(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_hex_bytes(v) for v in value]
    return value


class TrafficLogsResponse(CamelModel):
    """Paginated CoAP traffic logs response."""

    logs: list[TrafficLogEntry]
    total_count: int
    has_more: bool


class MeshStatsEntry(CamelModel):
    """Single mesh performance metrics window.

    Contains aggregated statistics for a time window including
    per-node metrics and field-wide totals.
    """

    timestamp: datetime
    window_seconds: float
    nodes: dict[str, Any]
    totals: dict[str, Any]


class MeshStatsResponse(CamelModel):
    """Paginated mesh stats response."""

    stats: list[MeshStatsEntry]
    total_count: int
    has_more: bool


class MeshTrendPointSchema(CamelModel):
    """One point on the mesh trendlines.

    Every metric is nullable and means it: null is "not measured in this bin",
    which is a different fact from zero. A chart that renders null as zero turns
    a quiet minute into an outage.
    """

    ts: datetime
    success_pct: float | None = None
    latency_p50_ms: float | None = None
    latency_p95_ms: float | None = None
    nodes_answering: int | None = None
    #: Only the 3 h range has this: cycle time is a fleet measurement and the
    #: rollups are per-node, so the longer ranges never stored one.
    cycle_seconds: float | None = None


class MeshTrendNodeRowSchema(CamelModel):
    """One node's reliability over the selected range, worst first."""

    node_id: str
    range_polls: int = 0
    range_success_pct: float | None = None
    rssi_avg_pct: int | None = None
    rssi_worst_pct: int | None = None
    latency_p50_ms: float | None = None
    latency_p95_ms: float | None = None


class MeshTrendGapSchema(CamelModel):
    """A stretch with no data — rendered as a band, never interpolated across."""

    start: datetime
    end: datetime


class MeshTrendsResponse(CamelModel):
    """Mesh trends for one range, and a statement of how they were measured.

    ``resolution`` and ``resolutionNote`` travel with the numbers rather than
    living in frontend copy, because copy drifts away from the query that
    produced them and the whole point is that the reader can tell 3 h per-poll
    detail from a 7 d ten-minute average.
    """

    mesh: str = Field(description="The mesh these trends are of, by its radio's id")
    range: str
    resolution: str
    resolution_note: str
    since: datetime
    points: list[MeshTrendPointSchema]
    nodes: list[MeshTrendNodeRowSchema]
    gaps: list[MeshTrendGapSchema]
