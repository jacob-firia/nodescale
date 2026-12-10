# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The node log reader: when a poll checks a node's log, and what one ``lget`` does with the reply."""

from __future__ import annotations

from typing import Any

import pytest

from src.mesh.features_desc import NODE_SET
from src.mesh.log_record import ERROR, SRC_CORE, WARNING, encode
from src.mesh.node_log_reader import LogBatch, NodeLogReader, strip_log_seq

pytestmark = pytest.mark.unit

MAC = "00:00:5E:EF:10:00:00:5F"


class Sink:
    def __init__(self, resume: tuple[int, int] | None = None) -> None:
        self.resume = resume
        self.batches: list[LogBatch] = []

    def resume_point(self, mac: str) -> tuple[int, int] | None:
        return self.resume

    def ingest(self, batch: LogBatch) -> None:
        self.batches.append(batch)


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def records(n: int, start_ms: int = 1000) -> bytes:
    return b"".join(encode("warn %d", [i], level=WARNING, source=SRC_CORE, uptime_ms=start_ms + i) for i in range(n))


def reader(sink: Sink, clock: Clock | None = None) -> NodeLogReader:
    return NodeLogReader(sink, check_interval_sec=300, watch_sec=60, clock=clock or Clock(), wall_clock=lambda: 5000.0)


def lget_replying(*replies: Any) -> tuple[list[list[Any]], Any]:
    sent: list[list[Any]] = []
    queue = list(replies)

    async def send(args: list[Any]) -> Any:
        sent.append(args)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    return sent, send


def test_strip_log_seq_takes_it_out_and_prunes_an_emptied_node_set() -> None:
    assert strip_log_seq({NODE_SET: {"logSeq": 7}, "envsns": {"t": 1}}) == ({"envsns": {"t": 1}}, 7)
    assert strip_log_seq({NODE_SET: {"logSeq": 7, "uptime": 9}}) == ({NODE_SET: {"uptime": 9}}, 7)
    assert strip_log_seq({NODE_SET: {}}) == ({NODE_SET: {}}, None)
    assert strip_log_seq({NODE_SET: {"logSeq": True}}) == ({}, None)


def test_a_check_rides_the_first_poll_then_waits_out_the_interval() -> None:
    clock = Clock()
    r = reader(Sink(), clock)
    targets = r.extra_targets(MAC)
    assert targets == {1: [37]}  # node.logSeq
    sent, send = lget_replying()
    import asyncio

    asyncio.run(r.on_log_seq(MAC, 0, 10, send))  # an empty ring: nothing to read
    assert sent == []
    assert r.extra_targets(MAC) is None
    clock.t += 299
    assert r.extra_targets(MAC) is None
    clock.t += 1
    assert r.extra_targets(MAC) == {1: [37]}


def test_a_watched_log_is_checked_on_every_poll() -> None:
    import asyncio

    clock = Clock()
    r = reader(Sink(), clock)
    asyncio.run(r.on_log_seq(MAC, 0, 10, lget_replying()[1]))
    r.watch(MAC)
    assert r.extra_targets(MAC) is not None
    clock.t += 61
    assert r.extra_targets(MAC) is None


@pytest.mark.asyncio
async def test_a_moved_seq_reads_from_the_cursor_and_advances_it() -> None:
    sink = Sink()
    r = reader(sink)
    sent, send = lget_replying([0xABCD, 0, 3, 3, records(3)])
    await r.on_log_seq(MAC, 3, 42, send)
    assert sent == [[0, 384]]
    (batch,) = sink.batches
    assert (batch.ring_id, batch.start, batch.next, batch.lost, batch.uptime_s) == (0xABCD, 0, 3, 0, 42)
    assert r.status(MAC)["cursor"] == 3
    # Nothing new: no lget.
    await r.on_log_seq(MAC, 3, 50, send)
    assert len(sent) == 1


@pytest.mark.asyncio
async def test_a_backlog_drains_one_lget_a_poll() -> None:
    sink = Sink()
    r = reader(sink)
    sent, send = lget_replying([1, 0, 2, 5, records(2)], [1, 0, 5, 5, records(3, 2000)])
    await r.on_log_seq(MAC, 5, 1, send)
    assert r.extra_targets(MAC) is not None  # more to read: the next poll checks again
    await r.on_log_seq(MAC, 5, 1, send)
    assert sent == [[0, 384], [2, 384]]
    assert [b.start for b in sink.batches] == [0, 2]


@pytest.mark.asyncio
async def test_records_overwritten_before_the_read_are_counted() -> None:
    sink = Sink(resume=(1, 2))
    r = reader(sink)
    sent, send = lget_replying([1, 10, 12, 12, records(2)])
    await r.on_log_seq(MAC, 12, 1, send)
    assert sent == [[2, 384]]
    (batch,) = sink.batches
    assert (batch.start, batch.lost) == (10, 8)


@pytest.mark.asyncio
async def test_a_new_ring_is_read_from_its_oldest_record() -> None:
    sink = Sink(resume=(1, 2))  # the old ring's cursor, which happens to fall in the new ring
    r = reader(sink)
    sent, send = lget_replying([2, 0, 4, 4, records(2)], [2, 0, 4, 4, records(4)])
    await r.on_log_seq(MAC, 4, 1, send)
    assert sink.batches == []  # read from the old cursor: thrown away
    await r.on_log_seq(MAC, 4, 1, send)
    assert sent == [[2, 384], [0, 384]]
    (batch,) = sink.batches
    assert (batch.ring_id, batch.start, batch.next) == (2, 0, 4)


@pytest.mark.asyncio
async def test_a_failed_lget_waits_for_the_next_poll() -> None:
    sink = Sink()
    r = reader(sink)
    _sent, send = lget_replying(TimeoutError(), [1, 0, 1, 1, records(1)])
    await r.on_log_seq(MAC, 1, 1, send)
    assert sink.batches == []
    assert r.status(MAC)["lget_failures"] == 1
    assert r.extra_targets(MAC) is not None
    await r.on_log_seq(MAC, 1, 1, send)
    assert len(sink.batches) == 1


@pytest.mark.asyncio
async def test_a_malformed_reply_is_counted_not_raised() -> None:
    r = reader(Sink())
    _, send = lget_replying("Unknown command")
    await r.on_log_seq(MAC, 4, 1, send)
    assert r.status(MAC)["lget_failures"] == 1


@pytest.mark.asyncio
async def test_a_reply_whose_count_disagrees_trusts_its_records() -> None:
    sink = Sink()
    r = reader(sink)
    one = encode("boom", [], level=ERROR, source=SRC_CORE, uptime_ms=5)
    _, send = lget_replying([1, 0, 3, 3, one])
    await r.on_log_seq(MAC, 3, 1, send)
    assert sink.batches[0].next == 1
    assert r.status(MAC)["cursor"] == 1


# ------------------------------------------------------------------ in the poll


@pytest.mark.asyncio
async def test_a_poll_carries_the_check_strips_logseq_and_reads_in_its_slot() -> None:
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.mesh.gateway import MeshGateway
    from src.mesh.node_proxy import TransportNodeProxy

    ring = records(2)
    replies = {"get": {1: {4: 42, 37: 2}}, "lget": [9, 0, 2, 2, ring]}
    calls: list[tuple[str, list[Any]]] = []

    async def send(uri: str, verb: str, args: list[Any], **_: Any) -> Any:
        calls.append((verb, args))
        return replies[verb]

    rpc = MagicMock()
    rpc.send_rpc_with_timeout = AsyncMock(side_effect=send)
    monitor = MagicMock()
    monitor.on_stuck_errno.return_value = None
    gw = MeshGateway(rpc=rpc, udp_rpc=MagicMock(), node_stuck_monitor=monitor)
    sync = MagicMock()
    sync.get_pending_desired_data.return_value = {}
    twin = TransportNodeProxy(MAC, "coap://[fd12::1]:5683", sync)
    twin.is_detached = True
    gw.registered_nodes[MAC] = twin
    sink = Sink()
    gw.log_reader = reader(sink)
    seen: list[dict[str, Any]] = []

    with (
        patch.object(gw, "_prior_feature_data", return_value=None),
        patch.object(gw, "_notify_update_observers", side_effect=lambda node, data=None: seen.append(data)),
        patch.object(gw, "_notify_status_change"),
    ):
        await gw.poll_node(twin)

    assert [verb for verb, _ in calls] == ["get", "lget"]
    assert calls[0][1][1] == {1: [37]}  # the check rode the poll's targets
    assert seen == [{NODE_SET: {"uptime": 42}}]  # the twin never saw logSeq
    (batch,) = sink.batches
    assert (batch.ring_id, batch.next, batch.uptime_s) == (9, 2, 42)
