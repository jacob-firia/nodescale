# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node registry for O(1) lookups.

Provides efficient storage and retrieval of mock nodes.
Designed to handle 600+ nodes efficiently.
"""

from __future__ import annotations

import bisect
import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterator

    from src.simulation.mock.core.base_node import MockNode, NodeState

log = logging.getLogger(__name__)


class NodeRegistry:
    """Registry for managing mock nodes with O(1) lookup.

    Provides:
    - Fast lookup by device_id
    - O(1) iteration support
    - O(log n) add/remove with maintained sort order
    - Statistics
    """

    def __init__(self) -> None:
        """Initialize an empty registry."""
        self._nodes: dict[str, MockNode] = {}
        self._sorted_ids: list[str] = []  # Maintained in sorted order

    def __len__(self) -> int:
        """Return the number of registered nodes."""
        return len(self._nodes)

    def __contains__(self, device_id: str) -> bool:
        """Check if a node is registered."""
        return device_id in self._nodes

    def __iter__(self) -> Iterator[MockNode]:
        """Iterate over all nodes."""
        return iter(self._nodes.values())

    def add(self, node: MockNode) -> None:
        """Register a node.

        Uses bisect for O(log n) insertion into sorted list.

        Args:
            node: The node to register

        Raises:
            ValueError: If a node with the same ID already exists
        """
        if node.device_id in self._nodes:
            raise ValueError(f"Node {node.device_id} already registered")
        self._nodes[node.device_id] = node
        # Insert into sorted list maintaining order - O(log n)
        bisect.insort(self._sorted_ids, node.device_id)
        log.debug(f"Registered node {node.device_id}")

    def remove(self, device_id: str) -> MockNode | None:
        """Remove and return a node.

        Uses bisect for O(log n) removal from sorted list.

        Args:
            device_id: The ID of the node to remove

        Returns:
            The removed node, or None if not found
        """
        node = self._nodes.pop(device_id, None)
        if node:
            # Remove from sorted list - O(log n) find + O(n) remove
            idx = bisect.bisect_left(self._sorted_ids, device_id)
            if idx < len(self._sorted_ids) and self._sorted_ids[idx] == device_id:
                self._sorted_ids.pop(idx)
            log.debug(f"Removed node {device_id}")
        return node

    def get(self, device_id: str) -> MockNode | None:
        """Get a node by ID.

        Args:
            device_id: The ID of the node to retrieve

        Returns:
            The node, or None if not found
        """
        return self._nodes.get(device_id)

    def clear(self) -> None:
        """Remove all nodes from the registry."""
        count = len(self._nodes)
        self._nodes.clear()
        self._sorted_ids.clear()
        log.info(f"Cleared {count} nodes from registry")

    def get_all(self) -> list[MockNode]:
        """Get all registered nodes.

        Returns:
            List of all nodes
        """
        return list(self._nodes.values())

    def get_by_type(self, node_type: str) -> list[MockNode]:
        """Get all nodes of a specific type.

        Args:
            node_type: The type to filter by (e.g., "envsensor", "firmware_update")

        Returns:
            List of matching nodes
        """
        return [n for n in self._nodes.values() if n.node_type == node_type]

    def get_online(self) -> list[MockNode]:
        """Get all online nodes.

        Returns:
            List of online nodes
        """
        return [n for n in self._nodes.values() if n.online]

    def get_offline(self) -> list[MockNode]:
        """Get all offline nodes.

        Returns:
            List of offline nodes
        """
        return [n for n in self._nodes.values() if not n.online]

    def get_states(self, limit: int = 50, cursor: str | None = None) -> tuple[list[NodeState], str | None]:
        """Get paginated node states for API responses.

        Uses pre-sorted list for O(log n) cursor lookup + O(limit) retrieval.

        Args:
            limit: Maximum number of states to return
            cursor: Device ID to start after (for pagination)

        Returns:
            Tuple of (list of NodeState, next cursor or None)
        """
        # Find starting position using binary search - O(log n)
        start_idx = 0
        if cursor:
            idx = bisect.bisect_left(self._sorted_ids, cursor)
            start_idx = idx + 1 if idx < len(self._sorted_ids) and self._sorted_ids[idx] == cursor else idx

        # Get the slice - O(limit)
        end_idx = min(start_idx + limit, len(self._sorted_ids))
        selected_ids = self._sorted_ids[start_idx:end_idx]

        states = [self._nodes[device_id].get_state() for device_id in selected_ids]

        # Determine next cursor
        next_cursor = selected_ids[-1] if end_idx < len(self._sorted_ids) else None

        return states, next_cursor

    def get_statistics(self) -> dict[str, Any]:
        """Get registry statistics.

        Returns:
            Dictionary with counts by type and status
        """
        online_count = 0
        offline_count = 0
        type_counts: dict[str, int] = {}

        for node in self._nodes.values():
            if node.online:
                online_count += 1
            else:
                offline_count += 1

            node_type = node.node_type
            type_counts[node_type] = type_counts.get(node_type, 0) + 1

        return {
            "total": len(self._nodes),
            "online": online_count,
            "offline": offline_count,
            "by_type": type_counts,
        }
