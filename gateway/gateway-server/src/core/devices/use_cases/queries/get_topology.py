# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Build the mesh topology response from the border router's graph, the store and the registry."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from src.core.devices.entities.node_entity import normalize_rssi
from src.core.devices.node_queries import get_all_configs, get_position_nv_view
from src.core.devices.rules.geo import resolve_node_latlng
from src.core.devices.rules.topology_rules import build_mesh_map, build_topology_links
from src.core.devices.schemas.topology_schemas import MeshMapEdge, MeshMapNode, TopologyLink, TopologyResponse
from src.mesh.border_router.contract import parent_view
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from src.mesh.border_router.contract import MeshGraph, MeshTechnology


def _extract_ip_from_uri(uri: str | None) -> str | None:
    """Extract IPv6 address from CoAP URI (e.g. coap://[fe80::1]:5683)."""
    if not uri:
        return None
    if "coap://[" in uri and "]:" in uri:
        start = uri.index("[") + 1
        end = uri.index("]:")
        return uri[start:end]
    return None


def _node_rows(store: Any, node_registry: Any) -> list[SimpleNamespace]:
    """Every configured node with its position, mesh address and own signal."""
    nodes = []
    for config in get_all_configs(store):
        node = node_registry.get(config.device_id)
        uri = node.connectivity.uri if node else None
        node_data = node.get_feature_data(NODE_SET) if node else None
        # -255 is "never reported a signal", not a reading — without this the
        # weak-links overlay draws every silent node as a critical red link and
        # tooltips a literal "-255 dBm".
        mesh_rssi = normalize_rssi(node_data.get("meshRssi")) if node_data else None
        # Position source of truth is nv_config["node"] (decimicrodegrees),
        # resolved to decimal degrees. build_topology_links passes node
        # lat/lng straight through including None, so feeding (None, None)
        # here passes a missing position through as null.
        lat, lng = resolve_node_latlng(get_position_nv_view(store, config.node_id))
        nodes.append(
            SimpleNamespace(
                node_id=config.node_id,
                device_id=config.device_id,
                lat=lat,
                lng=lng,
                ip_address=_extract_ip_from_uri(uri),
                link_mac=node.connectivity.link_mac if node else None,
                mesh_rssi=mesh_rssi,
            )
        )
    return nodes


def build_topology_response(
    graph: MeshGraph,
    technology: MeshTechnology,
    store: Any,
    node_registry: Any,
    gateway_lat: float | None,
    gateway_lng: float | None,
) -> TopologyResponse:
    """Build TopologyResponse from one read of the border router's graph.

    Both shapes come from the same read: the generic ``nodes``/``edges`` the
    map draws, and the original one-link-per-node ``links``, from the parent
    view every adapter derives from its graph. Caller is responsible for
    reading the graph and resolving the gateway position (which lives in the
    gateway service); we keep this query module free of cross-context
    application imports. A site whose location is not set passes None for
    both, and the map is told so rather than handed a made-up place.
    """
    node_rows = _node_rows(store, node_registry)
    position = (gateway_lat, gateway_lng)
    links = [TopologyLink(**link) for link in build_topology_links(parent_view(graph), node_rows, position)]
    nodes, edges = build_mesh_map(graph, node_rows, position, technology=technology)
    return TopologyResponse(
        links=links,
        gateway_lat=gateway_lat,
        gateway_lng=gateway_lng,
        technology=technology,
        as_of=graph.as_of,
        complete=graph.complete,
        unreachable=list(graph.unreachable),
        nodes=[MeshMapNode(**node) for node in nodes],
        edges=[MeshMapEdge(**edge) for edge in edges],
        gateway_location_set=gateway_lat is not None and gateway_lng is not None,
    )
