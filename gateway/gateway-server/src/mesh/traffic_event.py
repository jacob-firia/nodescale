# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Typed CoAP traffic event dataclasses for the in-memory ring buffer.

One frozen-slot dataclass per event variant the gateway records on the
mesh transport boundary. Each variant carries a ``type`` discriminator and
a ``to_dict()`` method returning the wire-format dict the API serialises
to JSON. Schema drift gets caught at write time instead of in the response
builder.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Optional, Union

if TYPE_CHECKING:
    from datetime import datetime


@dataclass(frozen=True, slots=True)
class CoAPRequestEvent:
    """Outgoing CoAP RPC request (decorator pre-call)."""

    ts: datetime
    uri: str
    func: str
    args_size: int
    has_desired: bool
    args: Optional[list[Any]] = None
    type: Literal["req"] = "req"

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "ts": self.ts.isoformat(),
            "type": self.type,
            "uri": self.uri,
            "func": self.func,
            "args_size": self.args_size,
            "has_desired": self.has_desired,
        }
        if self.args:
            d["args"] = self.args
        return d


@dataclass(frozen=True, slots=True)
class CoAPResponseEvent:
    """CoAP RPC response (decorator post-call success)."""

    ts: datetime
    uri: str
    func: str
    code: str
    payload_size: int
    latency_ms: float
    response: Optional[dict[str, Any]] = None
    type: Literal["resp"] = "resp"

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "ts": self.ts.isoformat(),
            "type": self.type,
            "uri": self.uri,
            "func": self.func,
            "code": self.code,
            "payload_size": self.payload_size,
            "latency_ms": self.latency_ms,
        }
        if self.response is not None:
            d["response"] = self.response
        return d


@dataclass(frozen=True, slots=True)
class CoAPTimeoutEvent:
    """CoAP RPC timeout (decorator post-call exception)."""

    ts: datetime
    uri: str
    func: str
    timeout_ms: float
    type: Literal["timeout"] = "timeout"

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts": self.ts.isoformat(),
            "type": self.type,
            "uri": self.uri,
            "func": self.func,
            "timeout_ms": self.timeout_ms,
        }


@dataclass(frozen=True, slots=True)
class CoAPErrorEvent:
    """CoAP RPC non-timeout error (decorator post-call exception)."""

    ts: datetime
    uri: str
    func: str
    error_type: str
    error: str
    type: Literal["error"] = "error"

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts": self.ts.isoformat(),
            "type": self.type,
            "uri": self.uri,
            "func": self.func,
            "error_type": self.error_type,
            "error": self.error,
        }


@dataclass(frozen=True, slots=True)
class CoAPCommandQueuedEvent:
    """Command queued for next poll. Stores property names only."""

    ts: datetime
    uri: str
    node_id: str
    feature_set: str
    properties: list[str]
    type: Literal["cmd_queued"] = "cmd_queued"

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts": self.ts.isoformat(),
            "type": self.type,
            "uri": self.uri,
            "node_id": self.node_id,
            "feature_set": self.feature_set,
            "properties": list(self.properties),
        }


@dataclass(frozen=True, slots=True)
class CoAPCommandSentEvent:
    """Command included in a poll, with the actual property values."""

    ts: datetime
    uri: str
    node_id: str
    feature_set: str
    properties: dict[str, Any]
    type: Literal["cmd_sent"] = "cmd_sent"

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts": self.ts.isoformat(),
            "type": self.type,
            "uri": self.uri,
            "node_id": self.node_id,
            "feature_set": self.feature_set,
            "properties": dict(self.properties),
        }


@dataclass(frozen=True, slots=True)
class CoAPCommandAckEvent:
    """Command acknowledged by the node. Carries queue-to-ack latency."""

    ts: datetime
    uri: str
    node_id: str
    feature_set: str
    latency_ms: float
    properties_sent: dict[str, Any]
    acknowledged_state: Optional[dict[str, Any]] = None
    type: Literal["cmd_ack"] = "cmd_ack"

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "ts": self.ts.isoformat(),
            "type": self.type,
            "uri": self.uri,
            "node_id": self.node_id,
            "feature_set": self.feature_set,
            "latency_ms": self.latency_ms,
            "properties_sent": dict(self.properties_sent),
        }
        if self.acknowledged_state is not None:
            d["acknowledged_state"] = self.acknowledged_state
        return d


TrafficEvent = Union[
    CoAPRequestEvent,
    CoAPResponseEvent,
    CoAPTimeoutEvent,
    CoAPErrorEvent,
    CoAPCommandQueuedEvent,
    CoAPCommandSentEvent,
    CoAPCommandAckEvent,
]
