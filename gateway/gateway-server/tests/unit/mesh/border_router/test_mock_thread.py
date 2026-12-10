# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The Thread-shaped mock mesh — what a laptop draws the map from without a radio.

``BORDER_ROUTER=mock`` with ``MOCK_MESH_TECHNOLOGY=thread`` turns the in-memory
fleet into a Thread partition: routers (at most 32) with children, uplinks of
every link-quality band, and — by default — the two things a real sweep gives a
map that a Wi-SUN graph never does: an uplink seen long ago, and a router that
did not answer.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.core.firmware.rules.mesh_depth import compute_node_depths
from src.mesh.border_router.contract import parent_view
from src.mesh.border_router.factory import create_border_router_adapter
from src.mesh.border_router.mock import MOCK_BORDER_ROUTER_KEY, MockBorderRouterAdapter
from src.mesh.border_router.mock_thread import MOCK_THREAD_STALE_AGE, thread_shaped_graph

pytestmark = pytest.mark.unit

AS_OF = datetime(2026, 9, 22, 12, 0, tzinfo=UTC)
FLEET = [f"wp_{i:03d}" for i in range(40)]


def _graph(ids: list[str] = FLEET, *, faults: bool = True):
    return thread_shaped_graph(ids, as_of=AS_OF, faults=faults)


def _uplinks(graph):
    return {e.src: e for e in graph.edges if e.kind in ("parent", "route")}


def test_the_fleet_is_routers_with_children() -> None:
    graph = _graph(faults=False)
    roles = {n.key: n.role for n in graph.nodes}
    assert roles.pop(MOCK_BORDER_ROUTER_KEY) == "border_router"
    assert set(roles) == set(FLEET)
    routers = [k for k, r in roles.items() if r == "router"]
    assert len(routers) == 10
    assert all(r == "leaf" for k, r in roles.items() if k not in routers)


def test_a_partition_never_has_more_than_32_routers() -> None:
    graph = _graph([f"wp_{i:03d}" for i in range(200)], faults=False)
    assert sum(1 for n in graph.nodes if n.role == "router") == 32


def test_routers_route_and_children_have_parents() -> None:
    graph = _graph(faults=False)
    roles = {n.key: n.role for n in graph.nodes}
    uplinks = _uplinks(graph)
    assert set(uplinks) == set(FLEET)
    for key, edge in uplinks.items():
        assert edge.kind == ("route" if roles[key] == "router" else "parent")
        if roles[key] == "leaf":
            assert roles[edge.dst] == "router"
    first_tier = [k for k, e in uplinks.items() if e.dst == MOCK_BORDER_ROUTER_KEY]
    assert len(first_tier) == 3


def test_every_colour_basis_and_band_appears() -> None:
    """Margin, RSSI-only and link-quality-only uplinks all occur, so every fallback is drawn."""
    edges = list(_uplinks(_graph(faults=False)).values())
    assert any(e.link_margin_db is not None for e in edges)
    assert any(e.link_margin_db is None and e.rssi_dbm is not None for e in edges)
    assert any(e.link_margin_db is None and e.rssi_dbm is None and e.lq_out is not None for e in edges)
    assert {e.lq_out for e in edges} >= {1, 2, 3}
    assert {e.source for e in edges} == {"border_router", "sweep", "node_reported"}


def test_spare_router_links_are_neighbor_edges() -> None:
    graph = _graph(faults=False)
    neighbors = [e for e in graph.edges if e.kind == "neighbor"]
    assert neighbors
    uplink_pairs = {frozenset((e.src, e.dst)) for e in _uplinks(graph).values()}
    assert not [e for e in neighbors if frozenset((e.src, e.dst)) in uplink_pairs]


def test_a_healthy_shape_is_complete_and_fresh() -> None:
    graph = _graph(faults=False)
    assert graph.complete is True
    assert graph.unreachable == ()
    assert all(AS_OF - e.observed_at < MOCK_THREAD_STALE_AGE for e in graph.edges)


def test_by_default_one_uplink_is_stale_and_one_router_did_not_answer() -> None:
    graph = _graph()
    stale = [e for e in graph.edges if AS_OF - e.observed_at >= MOCK_THREAD_STALE_AGE]
    assert len(stale) == 1
    assert stale[0].kind == "route"
    assert graph.complete is False
    (silent,) = graph.unreachable
    # Still drawn, from the gateway's own router table, but its children are unknown.
    silent_uplink = _uplinks(graph)[silent]
    assert (silent_uplink.source, silent_uplink.lq_out) == ("border_router", None)
    assert not [e for e in graph.edges if e.dst == silent and e.kind == "parent"]


def test_the_shape_is_the_same_on_every_read() -> None:
    assert _graph() == _graph()


def test_every_node_in_the_graph_gets_a_rollout_depth() -> None:
    graph = _graph()
    entries = parent_view(graph)
    depths = compute_node_depths(entries, {e.node_ipv6: e.node_ipv6 for e in entries})
    assert set(depths) == {e.node_ipv6 for e in entries}
    assert max(depths.values()) >= 2


def test_an_empty_fleet_is_an_empty_incomplete_graph() -> None:
    graph = _graph([])
    assert (graph.nodes, graph.edges, graph.complete) == ((), (), False)


async def test_the_adapter_reports_thread_and_offers_no_wisun_verbs() -> None:
    adapter = MockBorderRouterAdapter(registered_node_ids=lambda: FLEET, technology="thread")
    assert adapter.capabilities.technology == "thread"
    assert adapter.capabilities.has_parent_hierarchy is False
    assert adapter.network_refresh is None
    graph = await adapter.get_topology()
    assert graph.complete is False
    in_graph = {n.key for n in graph.nodes if n.role != "border_router"}
    assert {e.node_ipv6 for e in await adapter.topology_client.get_routing_graph()} == in_graph
    healthy = MockBorderRouterAdapter(registered_node_ids=lambda: FLEET, technology="thread", thread_faults=False)
    assert {e.node_ipv6 for e in await healthy.topology_client.get_routing_graph()} == set(FLEET)


def test_the_factory_builds_the_shape_it_is_asked_for() -> None:
    adapter = create_border_router_adapter("mock", mock_technology="thread")
    assert adapter.capabilities.technology == "thread"
    assert create_border_router_adapter("mock").capabilities.technology == "wisun"
