# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for build_topology_response position sourcing.

Verifies the topology builder resolves per-node positions from
nv_config["node"] (not the deprecated config.lat/lng columns) and
preserves null pass-through.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from src.core.devices.records import NodeConfig, PropertySyncEntry, PropertySyncSnapshot
from src.core.devices.use_cases.queries.get_topology import build_topology_response
from src.mesh.border_router.contract import Edge, MeshGraph, NodeRecord, TopologyEntry, graph_from_routing_entries
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


AS_OF = datetime(2026, 9, 22, 12, 0, tzinfo=UTC)


def _graph(entries: list[TopologyEntry]) -> MeshGraph:
    """A Wi-SUN-shaped graph, as the wsbrd and mock adapters build theirs."""
    return graph_from_routing_entries(entries, as_of=AS_OF, border_router_key="mock-border-router")


class _StubStore:
    """Exposes get_all(NodeConfig) and the per-node sync snapshots.

    Position comes from the sync table rather than the config blob, so a
    store stub that only knows about configs would leave every node unplaced.
    """

    def __init__(
        self,
        configs: list[NodeConfig],
        snapshots: dict[str, PropertySyncSnapshot] | None = None,
    ) -> None:
        self._configs = configs
        self._snapshots = snapshots or {}

    def get_all(self, record_type: type) -> list:
        if record_type is NodeConfig:
            return list(self._configs)
        return []

    def is_registered(self, record_type: type) -> bool:
        return record_type in (NodeConfig, PropertySyncSnapshot)

    def get(self, record_type: type, key: str):
        if record_type is PropertySyncSnapshot:
            return self._snapshots.get(key)
        return None


def _reported(node_id: str, values: dict[str, dict[str, object]]) -> PropertySyncSnapshot:
    """A snapshot whose properties the device has reported."""
    return PropertySyncSnapshot(
        node_id=node_id,
        entries={
            fs: {prop: PropertySyncEntry(reported=value) for prop, value in props.items()}
            for fs, props in values.items()
        },
    )


class _StubRegistry:
    def get(self, device_id: str):
        return None  # no live node -> uri/mesh_rssi None, position from config only


def _entry(node_ipv6: str, parents: list[str]) -> TopologyEntry:
    return TopologyEntry(node_ipv6=node_ipv6, is_leaf=False, parent_ipv6_addrs=parents)


def test_node_position_resolved_from_the_sync_table() -> None:
    # 400009000 -> 40.0009, -1050000000 -> -105.0 (decimicrodegrees).
    cfg = NodeConfig(
        node_id="N-1",
        device_id="AA:BB:CC:DD:EE:01",
        name="N-1",
    )
    snapshots = {"N-1": _reported("N-1", {NODE_SET: {"lat": 400009000, "lon": -1050000000}})}
    # The topology link is keyed by node MAC in mock mode; the entry's
    # node_ipv6 matches the device_id so build_topology_links resolves it.
    entries = [_entry("AA:BB:CC:DD:EE:01", [])]

    resp = build_topology_response(
        graph=_graph(entries),
        technology="wisun",
        store=_StubStore([cfg], snapshots),
        node_registry=_StubRegistry(),
        gateway_lat=40.0,
        gateway_lng=-105.0,
    )

    assert len(resp.links) == 1
    link = resp.links[0]
    assert link.node_lat == pytest.approx(40.0009)
    assert link.node_lng == -105.0


def test_node_with_no_position_passes_null_through() -> None:
    cfg = NodeConfig(
        node_id="N-1",
        device_id="AA:BB:CC:DD:EE:01",
        name="N-1",
    )
    # No snapshot at all: the device has neither reported a position nor been
    # given one.
    entries = [_entry("AA:BB:CC:DD:EE:01", [])]

    resp = build_topology_response(
        graph=_graph(entries),
        technology="wisun",
        store=_StubStore([cfg]),
        node_registry=_StubRegistry(),
        gateway_lat=40.0,
        gateway_lng=-105.0,
    )

    assert len(resp.links) == 1
    assert resp.links[0].node_lat is None
    assert resp.links[0].node_lng is None


class _LiveNode:
    """A registered node: where it registered from, and what it last reported."""

    def __init__(self, ipv6: str, mesh_rssi: int | None) -> None:
        self.connectivity = SimpleNamespace(uri=f"coap://[{ipv6}]:5683", link_mac=None)
        self._node_props: dict[str, object] = {"meshRssi": mesh_rssi} if mesh_rssi is not None else {}

    def get_feature_data(self, feature_set: str) -> dict[str, object] | None:
        return self._node_props if feature_set == NODE_SET else None


class _Registry:
    def __init__(self, nodes: dict[str, _LiveNode]) -> None:
        self._nodes = nodes

    def get(self, device_id: str) -> _LiveNode | None:
        return self._nodes.get(device_id)


def test_a_wisun_graph_serves_both_shapes_from_one_read() -> None:
    cfg = NodeConfig(node_id="N-1", device_id="AA:BB:CC:DD:EE:01", name="N-1")
    snapshots = {"N-1": _reported("N-1", {NODE_SET: {"lat": 400009000, "lon": -1050000000}})}
    registry = _Registry({"AA:BB:CC:DD:EE:01": _LiveNode("fd12::a", mesh_rssi=-60)})
    graph = graph_from_routing_entries(
        [_entry("fd12::1", []), _entry("fd12::a", ["fd12::1"])], as_of=AS_OF, border_router_key="fd12::1"
    )

    resp = build_topology_response(graph, "wisun", _StubStore([cfg], snapshots), registry, 40.0, -105.0)

    assert [(link.node_id, link.parent_id, link.mesh_rssi) for link in resp.links] == [("N-1", None, -60)]
    assert (resp.technology, resp.as_of, resp.complete) == ("wisun", AS_OF, True)
    assert {n.key: n.node_id for n in resp.nodes} == {"fd12::1": None, "fd12::a": "N-1"}
    (edge,) = resp.edges
    assert (edge.src, edge.dst, edge.uplink, edge.source) == ("fd12::a", "fd12::1", True, "border_router")
    # The node's own meshRssi colours its uplink, banded by signal quality.
    assert (edge.rssi_dbm, edge.quality, edge.quality_basis) == (-60, "good", "rssi")
    assert (edge.age_s, edge.stale) == (0, False)


def test_a_thread_graph_serves_its_readings_age_and_gaps() -> None:
    cfg = NodeConfig(node_id="N-2", device_id="AA:BB:CC:DD:EE:02", name="N-2")
    registry = _Registry({"AA:BB:CC:DD:EE:02": _LiveNode("fd00::2", mesh_rssi=None)})
    graph = MeshGraph(
        nodes=(
            NodeRecord(key="gw", role="border_router", addresses=("fd00::1",)),
            NodeRecord(key="18b4300000000002", role="router", addresses=("fd00::2",)),
            NodeRecord(key="18b4300000000009", role="router", addresses=("fd00::9",)),
        ),
        edges=(
            Edge(
                src="18b4300000000002",
                dst="gw",
                kind="route",
                observed_at=AS_OF - timedelta(minutes=20),
                source="sweep",
                lq_out=2,
                lq_in=3,
            ),
        ),
        as_of=AS_OF,
        complete=False,
        border_router_key="gw",
        unreachable=("18b4300000000009",),
    )

    resp = build_topology_response(graph, "thread", _StubStore([cfg]), registry, 40.0, -105.0)

    assert (resp.technology, resp.complete, resp.unreachable) == ("thread", False, ["18b4300000000009"])
    (edge,) = resp.edges
    assert (edge.quality, edge.quality_basis, edge.lq_out, edge.lq_in) == ("fair", "lq", 2, 3)
    assert (edge.age_s, edge.stale, edge.source) == (1200, True, "sweep")
    assert [link.node_id for link in resp.links] == ["N-2"]
