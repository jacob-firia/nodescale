# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the in-memory Store."""

from dataclasses import dataclass

import pytest

from src.infrastructure.store import Store

pytestmark = pytest.mark.unit


@dataclass(frozen=True)
class Widget:
    id: str
    name: str
    weight: float


@dataclass(frozen=True)
class Gadget:
    id: str
    color: str


class TestRegister:
    def test_register_record_type(self) -> None:
        store = Store()
        store.register(Widget)
        assert store.get(Widget, "w1") is None

    def test_get_unregistered_type_raises(self) -> None:
        store = Store()
        with pytest.raises(KeyError, match="not registered"):
            store.get(Widget, "w1")

    def test_register_with_persistent_flag(self) -> None:
        store = Store()
        store.register(Widget, persistent=True)
        assert store.get(Widget, "w1") is None

    def test_register_same_type_twice_raises(self) -> None:
        store = Store()
        store.register(Widget)
        with pytest.raises(ValueError, match="already registered"):
            store.register(Widget)


class TestGetPut:
    def test_put_and_get(self) -> None:
        store = Store()
        store.register(Widget)
        w = Widget(id="w1", name="Sprocket", weight=1.5)
        store.put(Widget, "w1", w)
        assert store.get(Widget, "w1") is w

    def test_get_missing_returns_none(self) -> None:
        store = Store()
        store.register(Widget)
        assert store.get(Widget, "missing") is None

    def test_put_replaces_existing(self) -> None:
        store = Store()
        store.register(Widget)
        w1 = Widget(id="w1", name="Old", weight=1.0)
        w2 = Widget(id="w1", name="New", weight=2.0)
        store.put(Widget, "w1", w1)
        store.put(Widget, "w1", w2)
        assert store.get(Widget, "w1") is w2

    def test_put_unregistered_type_raises(self) -> None:
        store = Store()
        w = Widget(id="w1", name="X", weight=0)
        with pytest.raises(KeyError, match="not registered"):
            store.put(Widget, "w1", w)

    def test_multiple_types_isolated(self) -> None:
        store = Store()
        store.register(Widget)
        store.register(Gadget)
        w = Widget(id="x", name="W", weight=1.0)
        g = Gadget(id="x", color="red")
        store.put(Widget, "x", w)
        store.put(Gadget, "x", g)
        assert store.get(Widget, "x") is w
        assert store.get(Gadget, "x") is g


class TestDelete:
    def test_delete_existing(self) -> None:
        store = Store()
        store.register(Widget)
        store.put(Widget, "w1", Widget(id="w1", name="X", weight=0))
        store.delete(Widget, "w1")
        assert store.get(Widget, "w1") is None

    def test_delete_missing_is_noop(self) -> None:
        store = Store()
        store.register(Widget)
        store.delete(Widget, "missing")


class TestGetAll:
    def test_get_all_empty(self) -> None:
        store = Store()
        store.register(Widget)
        assert store.get_all(Widget) == []

    def test_get_all_returns_all(self) -> None:
        store = Store()
        store.register(Widget)
        w1 = Widget(id="w1", name="A", weight=1.0)
        w2 = Widget(id="w2", name="B", weight=2.0)
        store.put(Widget, "w1", w1)
        store.put(Widget, "w2", w2)
        result = store.get_all(Widget)
        assert len(result) == 2
        assert {r.id for r in result} == {"w1", "w2"}


class TestQuery:
    def test_query_with_predicate(self) -> None:
        store = Store()
        store.register(Widget)
        store.put(Widget, "w1", Widget(id="w1", name="Heavy", weight=10.0))
        store.put(Widget, "w2", Widget(id="w2", name="Light", weight=0.5))
        store.put(Widget, "w3", Widget(id="w3", name="Medium", weight=5.0))
        heavy = store.query(Widget, lambda w: w.weight > 3.0)
        assert len(heavy) == 2
        assert {w.id for w in heavy} == {"w1", "w3"}

    def test_query_no_matches(self) -> None:
        store = Store()
        store.register(Widget)
        store.put(Widget, "w1", Widget(id="w1", name="X", weight=1.0))
        result = store.query(Widget, lambda w: w.weight > 100)
        assert result == []


class TestPersistenceCallback:
    def test_put_calls_persistence_callback(self) -> None:
        calls = []
        store = Store()
        store.register(Widget, persistent=True)
        store.set_persistence_callback(lambda rt, key, record: calls.append((rt, key, record)))

        w = Widget(id="w1", name="X", weight=1.0)
        store.put(Widget, "w1", w)
        assert len(calls) == 1
        assert calls[0] == (Widget, "w1", w)

    def test_put_ephemeral_does_not_call_callback(self) -> None:
        calls = []
        store = Store()
        store.register(Widget)
        store.set_persistence_callback(lambda rt, key, record: calls.append(1))

        store.put(Widget, "w1", Widget(id="w1", name="X", weight=1.0))
        assert len(calls) == 0

    def test_delete_calls_persistence_callback_with_none(self) -> None:
        calls = []
        store = Store()
        store.register(Widget, persistent=True)
        store.set_persistence_callback(lambda rt, key, record: calls.append((rt, key, record)))

        store.put(Widget, "w1", Widget(id="w1", name="X", weight=1.0))
        calls.clear()
        store.delete(Widget, "w1")
        assert len(calls) == 1
        assert calls[0] == (Widget, "w1", None)
