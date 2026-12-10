# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway's read of a node's tokenized log: ``logSeq`` says there is news, ``lget`` carries it.

A current-firmware node keeps its WARNING-and-above lines as records in a ring
(``firmware/docs/GatewayProtocol.md`` §4.6). Its ``node.logSeq`` is the
sequence number of the record not yet written, and is VOLATILE: the node sends
it only when a poll's ``targets`` names it. So this reader rides the polls the
gateway sends anyway:

* :meth:`NodeLogReader.extra_targets` adds ``node.logSeq`` to a node's poll
  every ``check_interval_sec``, and to every poll while the node's log is
  watched (open in the web app) or a read was asked for.
* :func:`strip_log_seq` takes ``logSeq`` out of the reply before the twin sees
  it, as ``reportSeq`` is taken, so a check neither churns the twin and its
  history nor moves the view models.
* :meth:`NodeLogReader.on_log_seq`, still inside the poll's node lock and poll
  slot, sends one ``lget`` when ``logSeq`` has passed the cursor, and hands the
  records to the :class:`LogSink`. At most one per node per poll, so a backlog
  drains over cycles rather than in a burst; a lost reply waits for the next
  check, and is never retransmitted in flight.

What the records say, and where they are kept, is the sink's
(``src.core.devices.node_log``). The cursor is the sink's too: it is the record
after the last one stored, so a gateway restart resumes where it stopped.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from time import monotonic, time
from typing import TYPE_CHECKING, Any, Protocol

from src.mesh.features_desc import NODE_SET
from src.mesh.log_record import split

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

log = logging.getLogger(__name__)

__all__ = [
    "LGET_MAX_BYTES",
    "LOG_SEQ_PROP",
    "LogBatch",
    "LogSink",
    "NodeLogReader",
    "strip_log_seq",
]

LOG_SEQ_PROP = "logSeq"
UPTIME_PROP = "uptime"

#: An ``lget``'s reply, at most: ``cmore``'s chunk, as large frames are lost at
#: two Wi-SUN hops.
LGET_MAX_BYTES = 384
#: How often a node's ``logSeq`` rides its poll when nobody is watching.
DEFAULT_CHECK_INTERVAL_SEC = 300.0
#: How long a look at a node's log keeps every poll checking it.
DEFAULT_WATCH_SEC = 60.0


def strip_log_seq(decoded: dict[str, Any]) -> tuple[dict[str, Any], int | None]:
    """Remove ``node.logSeq`` from a decoded reply, returning both parts.

    As :func:`src.mesh.ack_protocol.strip_report_seq`: a ``node`` emptied by the
    pop is pruned, a set the node reported empty is left alone, and a value that
    is not an int is treated as absent.
    """
    node_props = decoded.get(NODE_SET)
    if not isinstance(node_props, dict) or LOG_SEQ_PROP not in node_props:
        return decoded, None
    remaining = {k: v for k, v in node_props.items() if k != LOG_SEQ_PROP}
    payload = {
        key: (remaining if key == NODE_SET else value)
        for key, value in decoded.items()
        if key != NODE_SET or remaining
    }
    seq = node_props[LOG_SEQ_PROP]
    return payload, seq if isinstance(seq, int) and not isinstance(seq, bool) else None


@dataclass(frozen=True)
class LogBatch:
    """One ``lget`` reply, placed.

    ``records`` are whole records, the first of them sequence number ``start``;
    ``lost`` records before ``start`` were overwritten before the gateway read
    them. ``uptime_s`` is the node's ``node.uptime`` from the poll that carried
    ``logSeq``, received at ``received_at`` (epoch seconds), or None.
    """

    mac: str
    ring_id: int
    first: int
    start: int
    next: int
    end: int
    lost: int
    records: bytes
    received_at: float
    uptime_s: int | None


class LogSink(Protocol):
    """Where the records go (``src.core.devices.node_log.NodeLogService``)."""

    def resume_point(self, mac: str) -> tuple[int, int] | None:
        """``(ring_id, cursor)`` the gateway stopped at for this node, or None."""
        ...

    def ingest(self, batch: LogBatch) -> None:
        """Keep a batch's records. Must not raise into the poll."""
        ...


@dataclass
class _NodeState:
    ring_id: int | None = None
    cursor: int = 0
    last_check: float | None = None
    due: bool = True  # check on the next poll
    watch_until: float = 0.0
    lgets: int = 0
    lget_failures: int = 0


class NodeLogReader:
    """Decides when a node's poll checks its log, and reads the log when it moved."""

    def __init__(
        self,
        sink: LogSink,
        *,
        check_interval_sec: float = DEFAULT_CHECK_INTERVAL_SEC,
        watch_sec: float = DEFAULT_WATCH_SEC,
        max_bytes: int = LGET_MAX_BYTES,
        clock: Callable[[], float] = monotonic,
        wall_clock: Callable[[], float] = time,
    ) -> None:
        from src.mesh.features_desc import get_registry

        registry = get_registry()
        self._targets = {registry.get_feature_key(NODE_SET): [registry.get_key(NODE_SET, LOG_SEQ_PROP)]}
        self._sink = sink
        self.check_interval_sec = check_interval_sec
        self.watch_sec = watch_sec
        self.max_bytes = max_bytes
        self._clock = clock
        self._wall_clock = wall_clock
        self._nodes: dict[str, _NodeState] = {}

    def _state(self, mac: str) -> _NodeState:
        state = self._nodes.get(mac)
        if state is None:
            state = _NodeState()
            try:
                resume = self._sink.resume_point(mac)
            except Exception:
                log.warning("node log: no resume point for %s", mac, exc_info=True)
                resume = None
            if resume is not None:
                state.ring_id, state.cursor = resume
            self._nodes[mac] = state
        return state

    # ----- When to check -----

    def watch(self, mac: str) -> None:
        """Somebody is looking at this node's log: check it on every poll for a while."""
        state = self._state(mac)
        state.watch_until = self._clock() + self.watch_sec

    def request_check(self, mac: str) -> None:
        """Check this node's log on its next poll."""
        self._state(mac).due = True

    def extra_targets(self, mac: str) -> dict[int, list[int]] | None:
        """The wire targets this node's next ``get`` should carry for the log, or None."""
        state = self._state(mac)
        now = self._clock()
        if (
            state.due
            or now < state.watch_until
            or state.last_check is None
            or now - state.last_check >= self.check_interval_sec
        ):
            return {k: list(v) for k, v in self._targets.items()}
        return None

    def status(self, mac: str) -> dict[str, Any]:
        """The reader's view of one node, for the API."""
        state = self._state(mac)
        return {
            "ring_id": state.ring_id,
            "cursor": state.cursor,
            "last_check_ago_sec": None if state.last_check is None else round(self._clock() - state.last_check, 1),
            "watched": self._clock() < state.watch_until,
            "lgets": state.lgets,
            "lget_failures": state.lget_failures,
        }

    # ----- The read -----

    async def on_log_seq(
        self,
        mac: str,
        log_seq: int,
        uptime_s: int | None,
        send_lget: Callable[[list[Any]], Awaitable[Any]],
    ) -> None:
        """A poll brought ``logSeq``: read the log with one ``lget`` if it moved.

        Called inside the poll's node lock and poll slot. Never raises (but
        cancellation): a failed read waits for the next check.
        """
        state = self._state(mac)
        state.last_check = self._clock()
        state.due = False
        if state.ring_id is not None and log_seq == state.cursor:
            return
        if state.ring_id is None and log_seq == 0:
            return  # an empty ring, or a node that keeps none (older firmware reports 0)
        received_at = self._wall_clock()
        state.lgets += 1
        try:
            reply = await send_lget([state.cursor, self.max_bytes])
        except Exception as e:  # noqa: BLE001 -- the poll succeeded; the log waits for the next check
            state.lget_failures += 1
            state.due = True
            log.info("node log: lget to %s failed (%s); next check reads it", mac, type(e).__name__)
            return
        try:
            self._take(mac, state, reply, received_at, uptime_s)
        except Exception:
            state.lget_failures += 1
            log.warning("node log: could not take %s's lget reply %r", mac, reply, exc_info=True)

    def _take(self, mac: str, state: _NodeState, reply: Any, received_at: float, uptime_s: int | None) -> None:
        if not (isinstance(reply, list) and len(reply) == 5):
            raise ValueError("lget reply is not [ring_id, first, next, end, records]")
        ring_id, first, nxt, end, records = reply
        if not all(isinstance(v, int) for v in (ring_id, first, nxt, end)) or not isinstance(records, bytes):
            raise ValueError("lget reply has the wrong types")
        cursor = state.cursor
        # The node's rule: from the cursor while it is in the ring, else from the oldest.
        start = cursor if first <= cursor <= end else first
        if ring_id != state.ring_id:
            if state.ring_id is not None:
                log.info("node log: %s has a new ring %08x (was %08x)", mac, ring_id, state.ring_id)
            state.ring_id = ring_id
            if start != first:
                # The cursor was the old ring's: read this one from its oldest record.
                state.cursor = first
                state.due = True
                return
            lost = 0
        else:
            lost = max(0, first - cursor)
        count = sum(1 for _ in split(records))
        if count != nxt - start:
            log.warning("node log: %s's lget from %d says next %d but carries %d records", mac, start, nxt, count)
            nxt = start + count
        state.cursor = nxt
        if nxt < end:
            state.due = True  # more to read: the next poll carries on
        if count or lost:
            self._sink.ingest(
                LogBatch(
                    mac=mac,
                    ring_id=ring_id,
                    first=first,
                    start=start,
                    next=nxt,
                    end=end,
                    lost=lost,
                    records=records,
                    received_at=received_at,
                    uptime_s=uptime_s,
                )
            )
