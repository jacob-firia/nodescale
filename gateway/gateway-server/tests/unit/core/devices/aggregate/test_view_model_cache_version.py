# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The view-model cache's change token: ``version`` and ``on_change``.

A fleet answer memoized over the cached view models (KPI, the fleet summary, the
dashboard) is only as fresh as the token it keys on. The token has to move on
every change to what the cache serves and on nothing else, so it moves at the
three places the served set changes:

* a device's row moving from its MAC key to its node id, which drops the
  MAC-keyed row;
* a rebuilt view model whose change key differs from the one it replaces;
* a device being evicted.

``on_change`` listeners hear the MAC at each of those, so a per-device read
model can invalidate one row instead of the fleet.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.core.devices.aggregate.view_model_cache import ViewModelCache
from src.core.devices.aggregate.vm_build_inputs import VMBuildInputs

pytestmark = pytest.mark.unit

MAC = "AA:BB:CC:DD:EE:01"


class _VM:
    """The smallest view model the diff gate reads: a dict of fields."""

    def __init__(self, **fields: Any) -> None:
        self.fields = fields

    def model_dump(self, **_: Any) -> dict[str, Any]:
        return dict(self.fields)


class _Node:
    def __init__(self, mac: str = MAC) -> None:
        self.device_id = mac
        self.state = "AUTO"


def _cache() -> ViewModelCache:
    return ViewModelCache(node_vm_builder=lambda node, **_: _VM(mode=node.state))


def _listen(cache: ViewModelCache) -> list[str]:
    heard: list[str] = []
    cache.on_change(heard.append)
    return heard


def test_an_empty_cache_is_at_version_zero() -> None:
    assert _cache().version == 0


def test_the_first_store_moves_the_version_and_names_the_device() -> None:
    cache = _cache()
    heard = _listen(cache)

    cache.recompute_for_node(_Node(), {})

    assert cache.version == 1
    assert heard == [MAC]


def test_a_rebuild_with_the_same_change_key_moves_nothing() -> None:
    cache = _cache()
    node = _Node()
    cache.recompute_for_node(node, {})
    heard = _listen(cache)

    cache.recompute_for_node(node, {})

    assert cache.version == 1
    assert heard == []


def test_a_changed_view_model_moves_the_version_once() -> None:
    cache = _cache()
    node = _Node()
    cache.recompute_for_node(node, {})
    heard = _listen(cache)

    node.state = "HOLD"
    cache.recompute_for_node(node, {})

    assert cache.version == 2
    assert heard == [MAC]


def test_a_row_moving_to_its_node_id_moves_the_version_for_the_dropped_row() -> None:
    """The MAC-keyed row disappears from the served list, which is a change in itself."""
    cache = _cache()
    node = _Node()
    cache.recompute_for_node(node, {})
    heard = _listen(cache)

    cache.recompute_for_node(node, {}, inputs=VMBuildInputs(node_id="N-1"))

    assert [vm.fields for vm in cache.all_node_vms()] == [{"mode": "AUTO"}]
    # One move for the dropped MAC row, one store for the new node-id row.
    assert cache.version == 3
    assert heard == [MAC, MAC]


def test_evicting_a_device_moves_the_version() -> None:
    cache = _cache()
    cache.recompute_for_node(_Node(), {})
    heard = _listen(cache)

    cache.evict(MAC)

    assert cache.all_node_vms() == []
    assert cache.version == 2
    assert heard == [MAC]


def test_evicting_an_unknown_device_moves_nothing() -> None:
    cache = _cache()
    heard = _listen(cache)

    cache.evict(MAC)

    assert cache.version == 0
    assert heard == []


def test_a_fleet_rebuild_moves_the_version_once_per_changed_device() -> None:
    cache = _cache()
    nodes = [_Node(f"AA:BB:CC:DD:EE:0{i}") for i in range(1, 4)]
    for node in nodes:
        cache.recompute_for_node(node, {})
    heard = _listen(cache)

    nodes[1].state = "HOLD"
    cache.recompute_all({})

    assert cache.version == 4
    assert heard == [nodes[1].device_id]


def test_a_listener_that_raises_stops_neither_the_store_nor_the_next_listener() -> None:
    cache = _cache()

    def broken(_: str) -> None:
        raise RuntimeError("listener bug")

    cache.on_change(broken)
    heard = _listen(cache)

    cache.recompute_for_node(_Node(), {})

    assert cache.get_node_vm(MAC) is not None
    assert heard == [MAC]


class TestWhichFieldsMoveTheVersion:
    """Each version move names the fields that changed, so an operator can see what churns.

    A fleet answer keyed on ``version`` is recomputed on every move, so a field
    that changes on most polls costs every such answer its memo. The counts are
    how one is found without a profiler: a field with a count near the poll
    count is one to look at.
    """

    def test_a_change_counts_the_fields_that_changed(self) -> None:
        cache = ViewModelCache(node_vm_builder=lambda node, **_: _VM(mode=node.state, sensor={"level": 1}))
        node = _Node()
        cache.recompute_for_node(node, {})

        node.state = "HOLD"
        cache.recompute_for_node(node, {})
        cache.recompute_for_node(node, {})

        assert cache.field_changes == {"(new)": 1, "mode": 1}

    def test_nested_and_list_fields_are_counted_by_their_registry_path(self) -> None:
        levels = iter([1.0, 2.0])
        cache = ViewModelCache(
            node_vm_builder=lambda node, **_: _VM(sensor={"level": next(levels)}, links=[{"reason": node.state}])
        )
        node = _Node()
        cache.recompute_for_node(node, {})

        node.state = "HOLD"
        cache.recompute_for_node(node, {})

        assert cache.field_changes == {"(new)": 1, "sensor.level": 1, "links[].reason": 1}

    def test_an_eviction_is_counted(self) -> None:
        cache = _cache()
        cache.recompute_for_node(_Node(), {})

        cache.evict(MAC)

        assert cache.field_changes == {"(new)": 1, "(removed)": 1}
