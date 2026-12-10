# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the generic RingBuffer."""

from dataclasses import dataclass

import pytest

from src.core.shared.ring_buffer import RingBuffer

pytestmark = pytest.mark.unit


@dataclass(frozen=True)
class Event:
    id: int
    message: str


class TestAppendAndGetAll:
    def test_append_and_get_all(self) -> None:
        buf: RingBuffer[Event] = RingBuffer(capacity=10)
        buf.append(Event(1, "first"))
        buf.append(Event(2, "second"))
        result = buf.get_all()
        assert len(result) == 2
        assert result[0].id == 1
        assert result[1].id == 2

    def test_capacity_eviction(self) -> None:
        buf: RingBuffer[Event] = RingBuffer(capacity=3)
        buf.append(Event(1, "a"))
        buf.append(Event(2, "b"))
        buf.append(Event(3, "c"))
        buf.append(Event(4, "d"))  # evicts Event(1)
        result = buf.get_all()
        assert len(result) == 3
        assert result[0].id == 2
        assert result[-1].id == 4

    def test_empty_buffer(self) -> None:
        buf: RingBuffer[Event] = RingBuffer(capacity=5)
        assert buf.get_all() == []
        assert len(buf) == 0


class TestQuery:
    def test_query_with_predicate(self) -> None:
        buf: RingBuffer[Event] = RingBuffer(capacity=10)
        buf.append(Event(1, "error: disk full"))
        buf.append(Event(2, "info: ok"))
        buf.append(Event(3, "error: timeout"))
        errors = buf.query(lambda e: e.message.startswith("error"))
        assert len(errors) == 2
        assert errors[0].id == 1
        assert errors[1].id == 3

    def test_query_no_matches(self) -> None:
        buf: RingBuffer[Event] = RingBuffer(capacity=10)
        buf.append(Event(1, "ok"))
        result = buf.query(lambda e: e.id > 100)
        assert result == []


class TestNewestWhile:
    def test_returns_matching_suffix_oldest_first(self) -> None:
        buf: RingBuffer[Event] = RingBuffer(capacity=10)
        for i in range(1, 6):
            buf.append(Event(i, str(i)))
        assert [e.id for e in buf.newest_while(lambda e: e.id > 2)] == [3, 4, 5]

    def test_stops_at_first_non_match_from_the_tail(self) -> None:
        # The contract is the newest *run*, not every match: an older match
        # behind a non-match is not returned.
        buf: RingBuffer[Event] = RingBuffer(capacity=10)
        buf.append(Event(1, "error"))
        buf.append(Event(2, "info"))
        buf.append(Event(3, "error"))
        assert [e.id for e in buf.newest_while(lambda e: e.message == "error")] == [3]

    def test_never_evaluates_items_older_than_the_run(self) -> None:
        buf: RingBuffer[Event] = RingBuffer(capacity=100)
        for i in range(1, 101):
            buf.append(Event(i, str(i)))
        seen: list[int] = []

        def pred(e: Event) -> bool:
            seen.append(e.id)
            return e.id > 98

        assert [e.id for e in buf.newest_while(pred)] == [99, 100]
        assert seen == [100, 99, 98]

    def test_empty_and_no_match(self) -> None:
        buf: RingBuffer[Event] = RingBuffer(capacity=5)
        assert buf.newest_while(lambda e: True) == []
        buf.append(Event(1, "ok"))
        assert buf.newest_while(lambda e: e.id > 1) == []


class TestClear:
    def test_clear(self) -> None:
        buf: RingBuffer[Event] = RingBuffer(capacity=10)
        buf.append(Event(1, "a"))
        buf.append(Event(2, "b"))
        buf.clear()
        assert len(buf) == 0
        assert buf.get_all() == []


class TestLen:
    def test_len_tracks_count(self) -> None:
        buf: RingBuffer[Event] = RingBuffer(capacity=3)
        assert len(buf) == 0
        buf.append(Event(1, "a"))
        assert len(buf) == 1
        buf.append(Event(2, "b"))
        buf.append(Event(3, "c"))
        assert len(buf) == 3
        buf.append(Event(4, "d"))  # evicts, still 3
        assert len(buf) == 3
