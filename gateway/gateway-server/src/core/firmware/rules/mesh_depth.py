# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pure functions for computing mesh node depth from topology data.

Used by the rollout orchestrator to sort devices by distance from the
border router, so relay nodes finish their firmware update before their
children are triggered.
"""

from __future__ import annotations

from collections import deque
from typing import Any

from src.core.devices.rules.topology_rules import _canonicalize_ipv6


def extract_ip_from_uri(uri: str | None) -> str | None:
    """Extract IPv6 address from a CoAP URI (e.g. coap://[fe80::1]:5683)."""
    if not uri:
        return None
    if "coap://[" in uri and "]:" in uri:
        start = uri.index("[") + 1
        end = uri.index("]:")
        return uri[start:end]
    return None


def compute_node_depths(
    topology_entries: list[Any],
    node_ipv6_map: dict[str, str],
) -> dict[str, int]:
    """Compute mesh depth for each node from topology data.

    Depth 0 = direct child of the border router (parent not in the graph).
    Depth N+1 = child of a depth-N node.

    Args:
        topology_entries: TopologyEntry list from mesh_service.get_topology().
        node_ipv6_map: {node_id: canonical_ipv6} for devices in the
            rollout stage.

    Returns:
        {node_id: depth} for every node whose IPv6 appears in the
        topology.  Nodes not found in the topology are omitted.
    """
    if not topology_entries or not node_ipv6_map:
        return {}

    ipv6_to_parent: dict[str, str | None] = {}
    for entry in topology_entries:
        node = _canonicalize_ipv6(entry.node_ipv6)
        parent = _canonicalize_ipv6(entry.parent_ipv6_addrs[0]) if entry.parent_ipv6_addrs else None
        ipv6_to_parent[node] = parent

    # BFS from roots (nodes whose parent is not in the graph = direct BR children)
    ipv6_to_depth: dict[str, int] = {}
    children: dict[str | None, list[str]] = {}
    for node, parent in ipv6_to_parent.items():
        effective_parent = parent if parent in ipv6_to_parent else None
        children.setdefault(effective_parent, []).append(node)

    queue: deque[tuple[str, int]] = deque()
    for root in children.get(None, []):
        queue.append((root, 0))
        ipv6_to_depth[root] = 0

    while queue:
        node, depth = queue.popleft()
        for child in children.get(node, []):
            if child not in ipv6_to_depth:
                ipv6_to_depth[child] = depth + 1
                queue.append((child, depth + 1))

    # Map back to node IDs
    ipv6_to_node = {_canonicalize_ipv6(v): k for k, v in node_ipv6_map.items()}
    result: dict[str, int] = {}
    for ipv6, depth in ipv6_to_depth.items():
        wp_id = ipv6_to_node.get(ipv6)
        if wp_id is not None:
            result[wp_id] = depth

    return result
