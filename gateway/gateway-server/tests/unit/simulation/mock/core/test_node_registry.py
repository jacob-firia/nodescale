# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for NodeRegistry.

Tests O(1) lookup, O(log n) add/remove, pagination, and statistics.
"""

from typing import Any
from unittest.mock import MagicMock

import pytest


class MockNodeStub:
    """Stub for MockNode to avoid importing real implementation."""

    def __init__(self, device_id: str, node_type: str = "flow_meter", online: bool = True) -> None:
        self.device_id = device_id
        self._node_type = node_type
        self._online = online

    @property
    def node_type(self) -> str:
        return self._node_type

    @property
    def online(self) -> bool:
        return self._online

    def get_state(self) -> Any:
        """Return a mock state object."""
        return MagicMock(
            device_id=self.device_id,
            node_type=self._node_type,
            online=self._online,
        )


class TestNodeRegistry:
    """Tests for NodeRegistry class."""

    @pytest.fixture
    def registry(self) -> Any:
        """Create a fresh registry for each test."""
        from src.simulation.mock.core.node_registry import NodeRegistry

        return NodeRegistry()

    def test_add_node(self, registry: Any) -> None:
        """Test adding a node to the registry."""
        node = MockNodeStub("node-1")
        registry.add(node)

        assert len(registry) == 1
        assert "node-1" in registry
        assert registry.get("node-1") == node

    def test_add_duplicate_raises(self, registry: Any) -> None:
        """Test that adding a duplicate node raises ValueError."""
        node1 = MockNodeStub("node-1")
        node2 = MockNodeStub("node-1")  # Same ID

        registry.add(node1)
        with pytest.raises(ValueError, match="already registered"):
            registry.add(node2)

    def test_remove_node(self, registry: Any) -> None:
        """Test removing a node from the registry."""
        node = MockNodeStub("node-1")
        registry.add(node)

        removed = registry.remove("node-1")

        assert removed == node
        assert len(registry) == 0
        assert "node-1" not in registry

    def test_remove_nonexistent_returns_none(self, registry: Any) -> None:
        """Test removing a nonexistent node returns None."""
        result = registry.remove("nonexistent")
        assert result is None

    def test_get_nonexistent_returns_none(self, registry: Any) -> None:
        """Test getting a nonexistent node returns None."""
        result = registry.get("nonexistent")
        assert result is None

    def test_clear(self, registry: Any) -> None:
        """Test clearing all nodes from registry."""
        for i in range(5):
            registry.add(MockNodeStub(f"node-{i}"))

        assert len(registry) == 5
        registry.clear()
        assert len(registry) == 0

    def test_iteration(self, registry: Any) -> None:
        """Test iterating over all nodes."""
        nodes = [MockNodeStub(f"node-{i}") for i in range(3)]
        for node in nodes:
            registry.add(node)

        iterated = list(registry)
        assert len(iterated) == 3
        assert {n.device_id for n in iterated} == {"node-0", "node-1", "node-2"}

    def test_get_by_type(self, registry: Any) -> None:
        """Test filtering nodes by type."""
        registry.add(MockNodeStub("fm-1", node_type="flow_meter"))
        registry.add(MockNodeStub("fm-2", node_type="flow_meter"))
        registry.add(MockNodeStub("env-1", node_type="envsensor"))

        meters = registry.get_by_type("flow_meter")
        sensors = registry.get_by_type("envsensor")

        assert len(meters) == 2
        assert len(sensors) == 1
        assert all(n.node_type == "flow_meter" for n in meters)

    def test_get_online_offline(self, registry: Any) -> None:
        """Test filtering nodes by online status."""
        registry.add(MockNodeStub("node-1", online=True))
        registry.add(MockNodeStub("node-2", online=True))
        registry.add(MockNodeStub("node-3", online=False))

        online = registry.get_online()
        offline = registry.get_offline()

        assert len(online) == 2
        assert len(offline) == 1
        assert all(n.online for n in online)
        assert all(not n.online for n in offline)

    def test_get_statistics(self, registry: Any) -> None:
        """Test getting registry statistics."""
        registry.add(MockNodeStub("fm-1", node_type="flow_meter", online=True))
        registry.add(MockNodeStub("fm-2", node_type="flow_meter", online=False))
        registry.add(MockNodeStub("env-1", node_type="envsensor", online=True))

        stats = registry.get_statistics()

        assert stats["total"] == 3
        assert stats["online"] == 2
        assert stats["offline"] == 1
        assert stats["by_type"]["flow_meter"] == 2
        assert stats["by_type"]["envsensor"] == 1


class TestNodeRegistryPagination:
    """Tests for paginated retrieval from NodeRegistry."""

    @pytest.fixture
    def registry_with_nodes(self) -> Any:
        """Create a registry with 100 nodes for pagination tests."""
        from src.simulation.mock.core.node_registry import NodeRegistry

        registry = NodeRegistry()

        # Add nodes with sortable IDs
        for i in range(100):
            registry.add(MockNodeStub(f"node_{i:03d}"))

        return registry

    def test_pagination_first_page(self, registry_with_nodes: Any) -> None:
        """Test getting the first page of results."""
        states, next_cursor = registry_with_nodes.get_states(limit=10)

        assert len(states) == 10
        assert next_cursor is not None
        # First node should be node_000 (sorted)
        assert states[0].device_id == "node_000"

    def test_pagination_with_cursor(self, registry_with_nodes: Any) -> None:
        """Test pagination with cursor."""
        # Get first page
        states1, cursor1 = registry_with_nodes.get_states(limit=10)

        # Get second page using cursor
        states2, cursor2 = registry_with_nodes.get_states(limit=10, cursor=cursor1)

        assert len(states2) == 10
        # Second page should start after first page
        assert states2[0].device_id == "node_010"

    def test_pagination_last_page(self, registry_with_nodes: Any) -> None:
        """Test that last page returns None cursor."""
        # Get close to end
        states, cursor = registry_with_nodes.get_states(limit=10, cursor="node_089")

        assert len(states) == 10
        assert cursor is None  # No more pages

    def test_pagination_maintains_sort_order(self, registry_with_nodes: Any) -> None:
        """Test that pagination maintains consistent sort order."""
        all_states = []
        cursor = None

        # Collect all pages
        while True:
            states, cursor = registry_with_nodes.get_states(limit=25, cursor=cursor)
            all_states.extend(states)
            if cursor is None:
                break

        # Should have all 100 nodes
        assert len(all_states) == 100

        # Should be in sorted order
        ids = [s.device_id for s in all_states]
        assert ids == sorted(ids)

    def test_sorted_list_maintained_on_add(self, registry_with_nodes: Any) -> None:
        """Test that sorted list is maintained when adding nodes."""
        # Add node that should be in the middle
        registry_with_nodes.add(MockNodeStub("node_050a"))

        states, _ = registry_with_nodes.get_states(limit=101)
        ids = [s.device_id for s in states]

        assert ids == sorted(ids)
        assert "node_050a" in ids

    def test_sorted_list_maintained_on_remove(self, registry_with_nodes: Any) -> None:
        """Test that sorted list is maintained when removing nodes."""
        registry_with_nodes.remove("node_050")

        states, _ = registry_with_nodes.get_states(limit=100)
        ids = [s.device_id for s in states]

        assert len(ids) == 99
        assert ids == sorted(ids)
        assert "node_050" not in ids
