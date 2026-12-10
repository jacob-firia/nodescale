# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The NodeIndex tracks NodeConfig writes, not just startup hydration.

Before this wiring the index was populated once at boot, so a device
commissioned while the gateway ran was invisible to every node_id →
device lookup until the next restart.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.core.devices.composition import wire_node_index_to_store
from src.core.devices.device_domain import NodeIndex
from src.core.devices.records import NodeConfig


class _FakeStore:
    """Captures the registered observer and replays put/delete through it."""

    def __init__(self) -> None:
        self._observers: list[Any] = []

    def register_observer(self, record_type: type, observer: Any) -> None:
        assert record_type is NodeConfig
        self._observers.append(observer)

    def put(self, node_id: str, config: Any, source: str = "test") -> None:
        for observer in self._observers:
            observer(node_id, config, source)

    def delete(self, node_id: str, source: str = "test") -> None:
        for observer in self._observers:
            observer(node_id, None, source)


def _config(node_id: str, device_id: str) -> NodeConfig:
    return NodeConfig(node_id=node_id, device_id=device_id, name=node_id)


@pytest.fixture
def wired() -> tuple[_FakeStore, NodeIndex]:
    store = _FakeStore()
    index = NodeIndex()
    wire_node_index_to_store(store, index)
    return store, index


@pytest.mark.unit
class TestNodeIndexStoreWiring:
    def test_commissioning_after_startup_links_both_directions(self, wired: tuple[_FakeStore, NodeIndex]) -> None:
        store, index = wired

        store.put("node-aa:bb", _config("node-aa:bb", "aa:bb"), source="auto_commission")

        assert index.device_for("node-aa:bb") == "aa:bb"
        assert index.node_for("aa:bb") == "node-aa:bb"

    def test_delete_removes_the_link(self, wired: tuple[_FakeStore, NodeIndex]) -> None:
        store, index = wired
        store.put("N-1", _config("N-1", "aa:bb"))

        store.delete("N-1", source="delete_node")

        assert index.device_for("N-1") is None
        assert index.node_for("aa:bb") is None

    def test_config_with_no_device_id_removes_the_link(self, wired: tuple[_FakeStore, NodeIndex]) -> None:
        """A node can outlive its hardware; the index must not keep the MAC."""
        store, index = wired
        store.put("N-1", _config("N-1", "aa:bb"))

        store.put("N-1", _config("N-1", ""), source="decommission")

        assert index.device_for("N-1") is None
        assert index.node_for("aa:bb") is None

    def test_relink_to_a_replacement_device_drops_the_old_mac(self, wired: tuple[_FakeStore, NodeIndex]) -> None:
        store, index = wired
        store.put("N-1", _config("N-1", "old:mac"))

        store.put("N-1", _config("N-1", "new:mac"), source="recommission")

        assert index.device_for("N-1") == "new:mac"
        assert index.node_for("new:mac") == "N-1"
        assert index.node_for("old:mac") is None
