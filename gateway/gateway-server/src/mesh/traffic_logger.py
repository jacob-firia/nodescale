# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""CoAP traffic logger for debugging and optimization.

Logs detailed CoAP RPC traffic to an in-memory ring buffer for analysis:
- Request/response timing and sizes
- Decoded RPC calls and responses
- Timeout and error events
- Command lifecycle tracking

Storage: ``RingBuffer[TrafficEvent]`` (default capacity 1000), queryable
via ``get_entries``. The buffer holds typed dataclasses; ``get_entries``
serialises matching entries via ``event.to_dict()`` to preserve the exact
wire format that the API router consumes.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any, Optional

from src.core.shared.pagination import paginate_in_memory
from src.core.shared.ring_buffer import RingBuffer
from src.mesh.traffic_event import (
    CoAPCommandAckEvent,
    CoAPCommandQueuedEvent,
    CoAPCommandSentEvent,
    CoAPErrorEvent,
    CoAPRequestEvent,
    CoAPResponseEvent,
    CoAPTimeoutEvent,
    TrafficEvent,
)

log = logging.getLogger(__name__)


class CoAPTrafficLogger:
    """Logs CoAP RPC traffic to an in-memory ring buffer of typed events."""

    # Compatibility flag: decorators check getattr(logger, "enabled", False).
    enabled = True

    def __init__(self, maxlen: int = 1000):
        """Initialize CoAP traffic logger.

        Args:
            maxlen: Maximum number of events to keep in the ring buffer
                (default 1000). When full, the oldest event is evicted.
        """
        self._buffer: RingBuffer[TrafficEvent] = RingBuffer(maxlen)

    def get_entries(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
        log_type: str | None = None,
        uri: str | None = None,
        since: str | None = None,
        order: str = "desc",
    ) -> tuple[list[dict[str, Any]], int, bool]:
        """Query the in-memory buffer with filtering and pagination.

        Filtering happens on the typed events; matching events are
        serialised to dicts via ``to_dict()`` before pagination so the
        return shape is identical to the pre-refactor wire format.

        Returns:
            Tuple of ``(entries, total_count, has_more)`` where
            ``total_count`` is the size of the post-filter set.
        """
        events: list[TrafficEvent] = self._buffer.get_all()

        # Filter on typed fields (cheap, no dict round-trip).
        if log_type is not None:
            events = [e for e in events if e.type == log_type]
        if uri is not None:
            events = [e for e in events if uri in e.uri]
        if since is not None:
            # ``since`` is an ISO-8601 string. String compare is order-
            # equivalent to datetime compare for the canonicalised UTC
            # ISO format we emit, so keep the previous semantics.
            events = [e for e in events if e.ts.isoformat() >= since]

        dicts: list[dict[str, Any]] = [e.to_dict() for e in events]

        return paginate_in_memory(
            dicts,
            limit=limit,
            offset=offset,
            order=order,
            sort_key=lambda d: d.get("ts", ""),
        )

    def log_request(
        self,
        uri: str,
        func_name: str,
        args: list[Any],
        args_size: int,
        *,
        has_desired_props: bool = False,
    ) -> None:
        """Log outgoing CoAP RPC request."""
        self._buffer.append(
            CoAPRequestEvent(
                ts=datetime.now(UTC),
                uri=uri,
                func=func_name,
                args_size=args_size,
                has_desired=has_desired_props,
                args=list(args) if args else None,
            )
        )

    def log_response(
        self,
        uri: str,
        func_name: str,
        response_code: str,
        payload_size: int,
        latency_ms: float,
        decoded_response: Optional[dict[str, Any]] = None,
    ) -> None:
        """Log CoAP RPC response."""
        self._buffer.append(
            CoAPResponseEvent(
                ts=datetime.now(UTC),
                uri=uri,
                func=func_name,
                code=response_code,
                payload_size=payload_size,
                latency_ms=round(latency_ms, 2),
                response=decoded_response,
            )
        )

    def log_timeout(self, uri: str, func_name: str, timeout_ms: float) -> None:
        """Log CoAP RPC timeout event."""
        self._buffer.append(
            CoAPTimeoutEvent(
                ts=datetime.now(UTC),
                uri=uri,
                func=func_name,
                timeout_ms=round(timeout_ms, 2),
            )
        )

    def log_error(
        self,
        uri: str,
        func_name: str,
        error_type: str,
        error_message: str,
    ) -> None:
        """Log CoAP RPC error event."""
        self._buffer.append(
            CoAPErrorEvent(
                ts=datetime.now(UTC),
                uri=uri,
                func=func_name,
                error_type=error_type,
                error=error_message,
            )
        )

    def log_command_queued(
        self,
        uri: str,
        node_id: str,
        feature_set: str,
        properties: dict[str, Any],
    ) -> None:
        """Log command queued for next poll. Stores property names only."""
        self._buffer.append(
            CoAPCommandQueuedEvent(
                ts=datetime.now(UTC),
                uri=uri,
                node_id=node_id,
                feature_set=feature_set,
                properties=list(properties.keys()),
            )
        )

    def log_command_sent(
        self,
        uri: str,
        node_id: str,
        feature_set: str,
        properties: dict[str, Any],
    ) -> None:
        """Log command sent to node (included in poll)."""
        self._buffer.append(
            CoAPCommandSentEvent(
                ts=datetime.now(UTC),
                uri=uri,
                node_id=node_id,
                feature_set=feature_set,
                properties=dict(properties),
            )
        )

    def log_command_ack(
        self,
        uri: str,
        node_id: str,
        feature_set: str,
        latency_ms: float,
        properties_sent: dict[str, Any],
        acknowledged_state: Optional[dict[str, Any]] = None,
    ) -> None:
        """Log command acknowledged by node (response received)."""
        self._buffer.append(
            CoAPCommandAckEvent(
                ts=datetime.now(UTC),
                uri=uri,
                node_id=node_id,
                feature_set=feature_set,
                latency_ms=round(latency_ms, 2),
                properties_sent=dict(properties_sent),
                acknowledged_state=acknowledged_state,
            )
        )
