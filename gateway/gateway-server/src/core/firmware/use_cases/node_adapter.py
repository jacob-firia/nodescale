# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Adapter providing node lookup for the firmware rollout coordinator.

Returns a typed snapshot of node state (id, device_id, online).
Property writes go through src.core.devices.use_cases.commands.set_device_properties:
callers invoke the canonical write function directly.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional

from src.core.devices.node_queries import get_config

if TYPE_CHECKING:
    from src.core.devices.ports import MeshServicePort


@dataclass(frozen=True)
class NodeSnapshot:
    """Lightweight snapshot of node state for the rollout coordinator."""

    node_id: str
    device_id: str
    online: bool


class FirmwareNodeAdapter:
    """Adapter providing node lookups for RolloutCoordinator.

    Uses StorePort for node config lookup and MeshServicePort to read connectivity.
    Returns a frozen NodeSnapshot — property writes go through the canonical
    set_device_properties() function, NOT through this adapter.
    """

    def __init__(self, store: Any, mesh_service: MeshServicePort) -> None:
        self._store = store
        self._mesh_service = mesh_service

    def get_node_by_id(self, node_id: str) -> Optional[NodeSnapshot]:
        """Look up a node and return a snapshot; None if node missing."""
        config = get_config(self._store, node_id)
        if config is None:
            return None

        node = self._mesh_service.get_node(config.device_id)
        is_online = bool(node and getattr(node, "online", False))
        return NodeSnapshot(
            node_id=node_id,
            device_id=config.device_id,
            online=is_online,
        )
