# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The connector queue: order, bounds, and what survives a restart."""

from __future__ import annotations

import json
import stat
from typing import TYPE_CHECKING

from src.core.connector import queue as queue_module
from src.core.connector.payload import SCHEMA_ID
from src.core.connector.queue import COMPACT_AFTER, EventQueue

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _event(q: EventQueue, kind: str = "alarm", **data: object) -> dict:
    event = {"seq": q.next_seq(), "session": "s", "at": "t", "kind": kind, "data": dict(data)}
    q.append(event)
    return event


def test_events_come_out_in_order_and_seq_rises(tmp_path: Path) -> None:
    q = EventQueue(tmp_path / "q.jsonl")
    made = [_event(q, n=i) for i in range(5)]
    assert [e["seq"] for e in made] == [1, 2, 3, 4, 5]
    assert q.peek(3, 1 << 20) == made[:3]
    q.drop_through(3)
    assert q.peek(10, 1 << 20) == made[3:]


def test_peek_respects_the_byte_budget_but_always_gives_one(tmp_path: Path) -> None:
    q = EventQueue(tmp_path / "q.jsonl")
    _event(q, blob="x" * 500)
    _event(q, blob="y" * 500)
    assert len(q.peek(10, 100)) == 1
    assert len(q.peek(10, 1 << 20)) == 2


def test_undelivered_events_survive_a_restart_and_seq_continues(tmp_path: Path) -> None:
    path = tmp_path / "q.jsonl"
    q = EventQueue(path)
    for i in range(4):
        _event(q, n=i)
    q.drop_through(2)
    again = EventQueue(path)
    assert [e["seq"] for e in again.peek(10, 1 << 20)] == [3, 4]
    assert again.next_seq() == 5


def test_seq_continues_after_everything_was_delivered(tmp_path: Path) -> None:
    path = tmp_path / "q.jsonl"
    q = EventQueue(path)
    _event(q)
    _event(q)
    q.drop_through(2)
    assert EventQueue(path).next_seq() == 3


def test_a_line_cut_short_is_skipped(tmp_path: Path) -> None:
    path = tmp_path / "q.jsonl"
    q = EventQueue(path)
    _event(q, n=1)
    with path.open("a") as f:
        f.write('{"seq": 2, "kind": "ala')
    again = EventQueue(path)
    assert [e["seq"] for e in again.peek(10, 1 << 20)] == [1]


def test_when_full_the_oldest_heartbeat_goes_first(tmp_path: Path) -> None:
    q = EventQueue(tmp_path / "q.jsonl", max_events=3)
    a1 = _event(q, "alarm")
    _event(q, "heartbeat")
    a2 = _event(q, "alarm")
    a3 = _event(q, "alarm")
    assert q.peek(10, 1 << 20) == [a1, a2, a3]
    assert q.dropped == 1
    a4 = _event(q, "alarm")
    assert q.peek(10, 1 << 20) == [a2, a3, a4]
    assert q.dropped == 2


def test_the_byte_bound_holds(tmp_path: Path) -> None:
    q = EventQueue(tmp_path / "q.jsonl", max_bytes=1000)
    for _ in range(20):
        _event(q, blob="z" * 200)
    assert q.size_bytes <= 1000
    assert q.dropped > 0
    seqs = [e["seq"] for e in q.peek(100, 1 << 20)]
    assert seqs == sorted(seqs)
    assert seqs[-1] == 20


def test_files_are_private_and_compacted_when_drained(tmp_path: Path) -> None:
    path = tmp_path / "q.jsonl"
    q = EventQueue(path)
    _event(q)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    q.drop_through(1)
    assert path.read_text() == ""
    assert json.loads(path.with_suffix(".state").read_text()) == {"delivered": 1, "schema": SCHEMA_ID}
    assert stat.S_IMODE(path.with_suffix(".state").stat().st_mode) == 0o600


def test_events_appended_together_take_one_write_and_keep_their_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    q = EventQueue(tmp_path / "q.jsonl")
    first = _event(q)  # a new queue's first write also records its schema
    fsyncs: list[int] = []
    real = queue_module.os.fsync

    def fsync(fd: int) -> None:
        fsyncs.append(fd)
        real(fd)

    monkeypatch.setattr(queue_module.os, "fsync", fsync)
    made = [{"seq": q.next_seq() + i, "session": "s", "at": "t", "kind": "alarm", "data": {"n": i}} for i in range(5)]
    q.append_many(made)
    assert len(fsyncs) == 1
    assert q.peek(10, 1 << 20) == [first, *made]
    assert [e["seq"] for e in EventQueue(tmp_path / "q.jsonl").peek(10, 1 << 20)] == [1, 2, 3, 4, 5, 6]


def test_a_full_queue_rewrites_its_file_once_per_batch_of_drops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "q.jsonl"
    q = EventQueue(path, max_events=3)
    rewrites: list[int] = []
    real = EventQueue._rewrite

    def rewrite(self: EventQueue) -> None:
        rewrites.append(len(self))
        real(self)

    monkeypatch.setattr(EventQueue, "_rewrite", rewrite)
    for i in range(COMPACT_AFTER + 2):
        _event(q, n=i)
    assert rewrites == []  # COMPACT_AFTER - 1 dropped lines still in the file
    assert len(path.read_text().splitlines()) == COMPACT_AFTER + 2
    last = _event(q, n=COMPACT_AFTER + 2)
    assert rewrites == [3]
    assert len(path.read_text().splitlines()) == 3
    for i in range(10):
        _event(q, n=COMPACT_AFTER + 3 + i)
    assert rewrites == [3]
    assert q.dropped == COMPACT_AFTER + 10
    held = q.peek(10, 1 << 20)
    assert [e["seq"] for e in held] == [COMPACT_AFTER + 11, COMPACT_AFTER + 12, COMPACT_AFTER + 13]
    assert last["seq"] == COMPACT_AFTER + 3
    # The dropped lines still in the file are dropped again when it is read back.
    assert EventQueue(path, max_events=3).peek(10, 1 << 20) == held


def _write_earlier_build_queue(path: Path, state: dict | None, seqs: range) -> None:
    lines = [
        json.dumps({"seq": n, "session": "s", "at": "t", "kind": "alarm", "data": {"waypoint_id": "WP-1"}})
        for n in seqs
    ]
    path.write_text("".join(line + "\n" for line in lines))
    if state is not None:
        path.with_suffix(".state").write_text(json.dumps(state))


def test_a_queue_an_earlier_build_wrote_is_discarded_at_load(tmp_path: Path) -> None:
    path = tmp_path / "q.jsonl"
    _write_earlier_build_queue(path, {"delivered": 2}, range(1, 6))

    q = EventQueue(path)

    assert len(q) == 0
    assert q.discarded == 3
    assert path.read_text() == ""
    assert json.loads(path.with_suffix(".state").read_text()) == {"delivered": 5, "schema": SCHEMA_ID}
    # The next event leaves no seq a receiver has seen, and no reuse of the discarded ones.
    assert _event(q)["seq"] == 6


def test_a_queue_with_no_state_from_an_earlier_build_is_discarded(tmp_path: Path) -> None:
    path = tmp_path / "q.jsonl"
    _write_earlier_build_queue(path, None, range(1, 4))

    q = EventQueue(path)

    assert (len(q), q.discarded, q.next_seq()) == (0, 3, 4)


def test_a_queue_in_another_schema_is_discarded(tmp_path: Path) -> None:
    path = tmp_path / "q.jsonl"
    _write_earlier_build_queue(path, {"delivered": 0, "schema": "nodescale.connector/0"}, range(1, 3))

    assert EventQueue(path).discarded == 2


def test_a_queue_this_build_wrote_survives_a_restart_before_any_delivery(tmp_path: Path) -> None:
    path = tmp_path / "q.jsonl"
    q = EventQueue(path)
    made = [_event(q, n=i) for i in range(3)]

    again = EventQueue(path)

    assert again.discarded == 0
    assert again.peek(10, 1 << 20) == made
    assert again.next_seq() == 4


def test_a_new_queue_writes_nothing_until_its_first_event(tmp_path: Path) -> None:
    path = tmp_path / "q.jsonl"

    q = EventQueue(path)

    assert not path.exists()
    assert not path.with_suffix(".state").exists()
    _event(q)
    assert json.loads(path.with_suffix(".state").read_text()) == {"delivered": 0, "schema": SCHEMA_ID}
