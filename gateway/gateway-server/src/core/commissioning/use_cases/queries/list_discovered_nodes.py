# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Discovered nodes query — returns the sorted, paginated list of mesh-discovered nodes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from src.core.commissioning.rules.commissioning_rules import (
    build_discovered_node_dict,
    sort_discovered_nodes,
)
from src.core.commissioning.use_cases.schemas import DiscoveredNode
from src.core.devices.node_queries import get_commissioned_device_ids
from src.core.shared.schemas.pagination import PaginatedList

if TYPE_CHECKING:
    from src.core.devices.ports import StorePort


def list_discovered_nodes_query(
    *,
    gateway_service: Any,
    store: StorePort,
    node_registry: Any = None,
    device_type: Optional[str] = None,
    sort: str = "last_seen",
    order: str = "desc",
    limit: int = 25,
    offset: int = 0,
    item_model: type[DiscoveredNode] = DiscoveredNode,
) -> PaginatedList[DiscoveredNode]:
    """Return paginated list of uncommissioned discovered nodes.

    Each item is ``item_model``: the model the packs give the ``discovered_node``
    slot, or the core's.
    """
    if not gateway_service:
        return PaginatedList.from_offset(items=[], total_count=0, offset=offset, limit=limit)

    all_nodes = gateway_service.get_discovered_nodes()
    commissioned_device_ids = get_commissioned_device_ids(store)

    node_dicts = [
        build_discovered_node_dict(node, node_registry) for node in all_nodes if node.mac not in commissioned_device_ids
    ]
    if device_type is not None:
        node_dicts = [n for n in node_dicts if n.get("device_type") == device_type]

    sorted_nodes = sort_discovered_nodes(node_dicts, sort=sort, order=order)
    total = len(sorted_nodes)
    paginated = sorted_nodes[offset : offset + limit]
    items = [item_model(**n) for n in paginated]
    return PaginatedList.from_offset(items=items, total_count=total, offset=offset, limit=limit)
