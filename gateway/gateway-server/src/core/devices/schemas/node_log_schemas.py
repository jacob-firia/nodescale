# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""API schemas for a node's tokenized log (``GET /api/v1/nodes/{id}/log``)."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel

#: Records one read returns at most.
NODE_LOG_MAX_LIMIT = 1000


class NodeLogRecord(CamelModel):
    """One record of a node's log, decoded as well as the gateway's dictionary allows."""

    ring_id: int = Field(..., description="The node's ring the record came from; a new one after a power-on")
    seq: int = Field(..., description="The record's sequence number in its ring")
    level: str = Field(..., description="CRITICAL, ERROR or WARNING (the ring keeps WARNING and above)")
    source: str = Field(..., description="Who logged it: core, coproc or app")
    uptime_ms: int = Field(..., description="The node's uptime when it was logged, ms since its boot")
    time: datetime | None = Field(
        default=None,
        description="When it was logged, from the node's uptime; null for a boot the gateway did not see",
    )
    received_at: datetime = Field(..., description="When the gateway read it")
    text: str | None = Field(
        default=None, description="The line, decoded; null when the gateway has no format for its token"
    )
    token: str = Field(..., description="The format's token, 8 hex digits")
    args_hex: str | None = Field(default=None, description="The raw arguments, hex, when the record is undecoded")
    truncated: bool = Field(..., description="The node cut the record's arguments to fit")
    lost_before: int = Field(
        ..., description="Records overwritten in the node's ring before the gateway read them, just before this one"
    )
    alternatives: list[str] = Field(
        default_factory=list, description="Other texts, when two formats share the token and both fit"
    )


class NodeLogReaderStatus(CamelModel):
    """The gateway's read of this node's ring."""

    ring_id: int | None = None
    cursor: int = Field(..., description="The next record the gateway will read")
    last_check_ago_sec: float | None = Field(default=None, description="Seconds since a poll last carried logSeq")
    watched: bool = Field(..., description="Every poll checks the log while it is being viewed")
    lgets: int
    lget_failures: int


class NodeLogResponse(CamelModel):
    """A node's newest log records, newest first."""

    records: list[NodeLogRecord]
    reader: NodeLogReaderStatus | None = None
    formats: int = Field(..., description="Formats in the gateway's dictionary")
