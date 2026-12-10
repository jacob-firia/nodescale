# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for Store.register_observer and source-tagged writes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from src.infrastructure.store.store import Store


@dataclass(frozen=True)
class _TestRecord:
    key: str
    value: int


@pytest.fixture
def store() -> Store:
    s = Store()
    s.register(_TestRecord, persistent=False)
    return s


def test_observer_called_on_put(store: Store) -> None:
    calls: list[tuple[str, _TestRecord, str | None]] = []
    store.register_observer(_TestRecord, lambda key, rec, source: calls.append((key, rec, source)))
    rec = _TestRecord(key="a", value=1)
    store.put(_TestRecord, "a", rec)
    assert calls == [("a", rec, None)]


def test_observer_receives_source(store: Store) -> None:
    received: list[str | None] = []
    store.register_observer(_TestRecord, lambda key, rec, source: received.append(source))
    rec = _TestRecord(key="b", value=2)
    store.put(_TestRecord, "b", rec, source="commissioning")
    assert received == ["commissioning"]


def test_observer_called_on_delete_with_none_record(store: Store) -> None:
    calls: list[tuple[str, Any, str | None]] = []
    store.register_observer(_TestRecord, lambda key, rec, source: calls.append((key, rec, source)))
    rec = _TestRecord(key="c", value=3)
    store.put(_TestRecord, "c", rec)
    store.delete(_TestRecord, "c", source="cleanup")
    assert calls[-1] == ("c", None, "cleanup")


def test_multiple_observers_all_fire(store: Store) -> None:
    calls_a: list[str] = []
    calls_b: list[str] = []
    store.register_observer(_TestRecord, lambda key, rec, source: calls_a.append(key))
    store.register_observer(_TestRecord, lambda key, rec, source: calls_b.append(key))
    store.put(_TestRecord, "x", _TestRecord(key="x", value=1))
    assert calls_a == ["x"]
    assert calls_b == ["x"]


def test_observer_for_other_type_not_called(store: Store) -> None:
    @dataclass(frozen=True)
    class _Other:
        x: int

    store.register(_Other, persistent=False)
    other_calls: list[Any] = []
    record_calls: list[Any] = []
    store.register_observer(_Other, lambda *args: other_calls.append(args))
    store.register_observer(_TestRecord, lambda *args: record_calls.append(args))

    store.put(_TestRecord, "x", _TestRecord(key="x", value=1))

    assert len(record_calls) == 1
    assert other_calls == []


def test_observer_exception_does_not_break_put(store: Store, caplog: pytest.LogCaptureFixture) -> None:
    def bad_observer(key: str, rec: Any, source: str | None) -> None:
        raise RuntimeError("boom")

    calls: list[str] = []
    store.register_observer(_TestRecord, bad_observer)
    store.register_observer(_TestRecord, lambda key, rec, source: calls.append(key))

    rec = _TestRecord(key="x", value=1)
    store.put(_TestRecord, "x", rec)

    # Bad observer logged but did not block the second observer or the put
    assert calls == ["x"]
    assert store.get(_TestRecord, "x") == rec


def test_register_observer_unknown_type_raises() -> None:
    store = Store()

    @dataclass(frozen=True)
    class _Unregistered:
        x: int

    with pytest.raises(KeyError):
        store.register_observer(_Unregistered, lambda *args: None)


def test_put_without_source_passes_none_to_observer(store: Store) -> None:
    received: list[str | None] = []
    store.register_observer(_TestRecord, lambda key, rec, source: received.append(source))
    store.put(_TestRecord, "a", _TestRecord(key="a", value=1))
    assert received == [None]


def test_observer_fires_after_persistence_callback() -> None:
    order: list[str] = []
    s = Store()
    s.register(_TestRecord, persistent=True)
    s.set_persistence_callback(lambda *_: order.append("persistence"))
    s.register_observer(_TestRecord, lambda *_: order.append("observer"))
    s.put(_TestRecord, "x", _TestRecord(key="x", value=1))
    assert order == ["persistence", "observer"]


def test_delete_observer_fires_after_persistence_callback() -> None:
    order: list[str] = []
    s = Store()
    s.register(_TestRecord, persistent=True)
    s.put(_TestRecord, "x", _TestRecord(key="x", value=1))
    s.set_persistence_callback(lambda *_: order.append("persistence"))
    s.register_observer(_TestRecord, lambda *_: order.append("observer"))
    s.delete(_TestRecord, "x")
    assert order == ["persistence", "observer"]
