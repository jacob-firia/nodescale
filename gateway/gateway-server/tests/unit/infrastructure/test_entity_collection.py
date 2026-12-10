# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for EntityCollection generic CRUD with projection-on-read."""

from dataclasses import dataclass

from src.infrastructure.entity_store import EntityCollection


@dataclass(frozen=True)
class _RawItem:
    name: str
    value: int


@dataclass(frozen=True)
class _ProjectedItem:
    name: str
    value: int
    doubled: int


def _project(raw: _RawItem) -> _ProjectedItem:
    return _ProjectedItem(name=raw.name, value=raw.value, doubled=raw.value * 2)


class TestPutAndGet:
    def test_get_returns_projected(self):
        col: EntityCollection[_RawItem, _ProjectedItem] = EntityCollection(_project)
        col.put("a", _RawItem("a", 5))
        result = col.get("a")
        assert result is not None
        assert result.doubled == 10

    def test_get_missing_returns_none(self):
        col: EntityCollection[_RawItem, _ProjectedItem] = EntityCollection(_project)
        assert col.get("missing") is None

    def test_get_raw_bypasses_projection(self):
        col: EntityCollection[_RawItem, _ProjectedItem] = EntityCollection(_project)
        col.put("a", _RawItem("a", 5))
        raw = col.get_raw("a")
        assert raw is not None
        assert raw.value == 5
        assert not hasattr(raw, "doubled")

    def test_put_replaces_existing(self):
        col: EntityCollection[_RawItem, _ProjectedItem] = EntityCollection(_project)
        col.put("a", _RawItem("a", 5))
        col.put("a", _RawItem("a", 10))
        result = col.get("a")
        assert result is not None
        assert result.doubled == 20

    def test_projection_runs_on_every_get(self):
        call_count = 0

        def counting_project(raw: _RawItem) -> _ProjectedItem:
            nonlocal call_count
            call_count += 1
            return _project(raw)

        col: EntityCollection[_RawItem, _ProjectedItem] = EntityCollection(counting_project)
        col.put("a", _RawItem("a", 5))
        col.get("a")
        col.get("a")
        col.get("a")
        assert call_count == 3


class TestGetAll:
    def test_returns_all_projected(self):
        col: EntityCollection[_RawItem, _ProjectedItem] = EntityCollection(_project)
        col.put("a", _RawItem("a", 1))
        col.put("b", _RawItem("b", 2))
        results = col.get_all()
        assert len(results) == 2
        values = {r.name: r.doubled for r in results}
        assert values == {"a": 2, "b": 4}

    def test_empty_collection_returns_empty_list(self):
        col: EntityCollection[_RawItem, _ProjectedItem] = EntityCollection(_project)
        assert col.get_all() == []


class TestDelete:
    def test_delete_removes_item(self):
        col: EntityCollection[_RawItem, _ProjectedItem] = EntityCollection(_project)
        col.put("a", _RawItem("a", 5))
        assert col.delete("a") is True
        assert col.get("a") is None

    def test_delete_missing_returns_false(self):
        col: EntityCollection[_RawItem, _ProjectedItem] = EntityCollection(_project)
        assert col.delete("missing") is False

    def test_delete_updates_len(self):
        col: EntityCollection[_RawItem, _ProjectedItem] = EntityCollection(_project)
        col.put("a", _RawItem("a", 5))
        assert len(col) == 1
        col.delete("a")
        assert len(col) == 0


class TestQuery:
    def test_query_filters_projected(self):
        col: EntityCollection[_RawItem, _ProjectedItem] = EntityCollection(_project)
        col.put("a", _RawItem("a", 1))
        col.put("b", _RawItem("b", 5))
        col.put("c", _RawItem("c", 10))
        results = col.query(lambda e: e.doubled > 5)
        assert len(results) == 2
        names = {r.name for r in results}
        assert names == {"b", "c"}


class TestKeys:
    def test_keys_returns_all_keys(self):
        col: EntityCollection[_RawItem, _ProjectedItem] = EntityCollection(_project)
        col.put("x", _RawItem("x", 1))
        col.put("y", _RawItem("y", 2))
        assert set(col.keys()) == {"x", "y"}


class TestLen:
    def test_len_reflects_items(self):
        col: EntityCollection[_RawItem, _ProjectedItem] = EntityCollection(_project)
        assert len(col) == 0
        col.put("a", _RawItem("a", 1))
        assert len(col) == 1
        col.put("b", _RawItem("b", 2))
        assert len(col) == 2


class TestClear:
    def test_clear_removes_all(self):
        col: EntityCollection[_RawItem, _ProjectedItem] = EntityCollection(_project)
        col.put("a", _RawItem("a", 1))
        col.put("b", _RawItem("b", 2))
        col.clear()
        assert len(col) == 0
        assert col.get_all() == []
