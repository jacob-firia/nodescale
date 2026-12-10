# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The border-router contract's generic graph, built from a parent-pointer view.

Every adapter owes the gateway two views of the mesh: today's parent-pointer
list (``TopologyEntry``) that the site map, rollout ordering and Ring 3 read,
and the generic ``MeshGraph`` — nodes plus an edge list — that a stack without
a parent hierarchy (Thread routers) can fill honestly. These tests pin how the
first becomes the second, because both passive adapters build their graph
through the same helper.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.core.firmware.rules.mesh_depth import compute_node_depths
from src.mesh.border_router.contract import (
    BORDER_ROUTER_KINDS,
    Capabilities,
    Edge,
    MeshGraph,
    NodeRecord,
    TopologyEntry,
    graph_from_routing_entries,
    parent_view,
)
from src.mesh.coap_rpc import WISUN_TIMING

pytestmark = pytest.mark.unit

AS_OF = datetime(2026, 9, 22, 12, 0, tzinfo=UTC)
BR = "fd12:3456::1"


def _entries() -> list[TopologyEntry]:
    return [
        TopologyEntry(node_ipv6=BR, is_leaf=False, parent_ipv6_addrs=[]),
        TopologyEntry(node_ipv6="fd12:3456::a", is_leaf=False, parent_ipv6_addrs=[BR]),
        TopologyEntry(
            node_ipv6="fd12:3456::b",
            is_leaf=True,
            parent_ipv6_addrs=["fd12:3456::a", BR],
        ),
    ]


def test_the_selector_accepts_exactly_three_kinds() -> None:
    assert BORDER_ROUTER_KINDS == ("wsbrd", "openthread", "mock")


def test_capabilities_are_immutable() -> None:
    caps = Capabilities(
        technology="wisun",
        passive_full_topology=True,
        has_parent_hierarchy=True,
        mesh_wide_link_metrics=False,
        refresh_operations=(),
        max_routing_nodes=None,
        logs_rcp_faults=True,
        timing=WISUN_TIMING,
        ids_are_eui64=True,
    )
    with pytest.raises(AttributeError):
        caps.technology = "thread"  # type: ignore[misc]


def test_every_entry_becomes_a_node() -> None:
    graph = graph_from_routing_entries(_entries(), as_of=AS_OF, border_router_key=BR)
    assert {n.key for n in graph.nodes} == {BR, "fd12:3456::a", "fd12:3456::b"}


def test_roles_follow_the_border_router_key_and_the_leaf_flag() -> None:
    graph = graph_from_routing_entries(_entries(), as_of=AS_OF, border_router_key=BR)
    roles = {n.key: n.role for n in graph.nodes}
    assert roles == {BR: "border_router", "fd12:3456::a": "router", "fd12:3456::b": "leaf"}


def test_each_parent_is_a_parent_edge_ranked_by_preference() -> None:
    graph = graph_from_routing_entries(_entries(), as_of=AS_OF, border_router_key=BR)
    b_edges = sorted((e for e in graph.edges if e.src == "fd12:3456::b"), key=lambda e: e.preference)
    assert [(e.dst, e.kind, e.preference) for e in b_edges] == [
        ("fd12:3456::a", "parent", 0),
        (BR, "parent", 1),
    ]


def test_a_parentless_node_that_is_not_the_border_router_hangs_off_it() -> None:
    """The mock tree lists its first tier with no parent and no border-router
    entry at all; the contract says those nodes sit directly on the border
    router, so the generic graph draws that edge instead of an island."""
    entries = [TopologyEntry(node_ipv6="wp_000", is_leaf=False, parent_ipv6_addrs=[])]
    graph = graph_from_routing_entries(entries, as_of=AS_OF, border_router_key="border-router")
    assert {(n.key, n.role) for n in graph.nodes} == {("wp_000", "router"), ("border-router", "border_router")}
    assert [(e.src, e.dst, e.kind) for e in graph.edges] == [("wp_000", "border-router", "parent")]


def test_every_edge_endpoint_is_a_node() -> None:
    """A parent that is not itself listed still gets a node, so a renderer never
    meets an edge to nowhere."""
    entries = [TopologyEntry(node_ipv6="fd12:3456::c", is_leaf=True, parent_ipv6_addrs=["fd12:3456::9"])]
    graph = graph_from_routing_entries(entries, as_of=AS_OF, border_router_key=None)
    keys = {n.key for n in graph.nodes}
    assert all(e.src in keys and e.dst in keys for e in graph.edges)
    assert {n.key: n.role for n in graph.nodes}["fd12:3456::9"] == "unknown"


def test_addresses_are_canonicalized_so_keys_join() -> None:
    entries = [
        TopologyEntry(node_ipv6="fd12:3456:0:0:0:0:0:1", is_leaf=False, parent_ipv6_addrs=[]),
        TopologyEntry(node_ipv6="fd12:3456::a", is_leaf=False, parent_ipv6_addrs=["fd12:3456:0::1"]),
    ]
    graph = graph_from_routing_entries(entries, as_of=AS_OF, border_router_key="fd12:3456::1")
    assert {n.key for n in graph.nodes} == {"fd12:3456::1", "fd12:3456::a"}


def test_a_non_empty_graph_is_complete_and_stamped() -> None:
    graph = graph_from_routing_entries(_entries(), as_of=AS_OF, border_router_key=BR)
    assert graph.complete is True
    assert graph.as_of == AS_OF
    assert graph.border_router_key == BR
    assert all(e.observed_at == AS_OF for e in graph.edges)


def test_an_empty_graph_does_not_claim_completeness() -> None:
    """wsbrd's reader answers [] both for "no mesh" and for "no D-Bus"; an empty
    read cannot vouch that nothing is there."""
    graph = graph_from_routing_entries([], as_of=AS_OF, border_router_key=None)
    assert graph.nodes == ()
    assert graph.complete is False


def test_eui64_is_filled_only_when_the_adapter_knows_it() -> None:
    graph = graph_from_routing_entries(
        _entries(),
        as_of=AS_OF,
        border_router_key=BR,
        eui64_of=lambda key: "0011223344556677" if key == "fd12:3456::a" else None,
    )
    eui = {n.key: n.eui64 for n in graph.nodes}
    assert eui == {BR: None, "fd12:3456::a": "0011223344556677", "fd12:3456::b": None}


def test_a_routing_graphs_edges_are_the_border_routers_and_carry_no_readings() -> None:
    """wsbrd's RoutingGraph names parents only; a link's signal comes from the node, later."""
    graph = graph_from_routing_entries(_entries(), as_of=AS_OF, border_router_key=BR)
    assert {e.source for e in graph.edges} == {"border_router"}
    readings = {(e.lq_out, e.lq_in, e.link_margin_db, e.rssi_dbm, e.path_cost) for e in graph.edges}
    assert readings == {(None, None, None, None, None)}


# -- the parent-pointer view, derived back from a graph -------------------------
#
# Rollout depth, the legacy map links and Ring 3 read one parent per node. Every
# adapter now derives that view from its graph with one function, so these pin
# that a routing graph survives the round trip unchanged and that a Thread-style
# graph (EUI-64 keys, route edges, loops) yields a view those consumers can use.


def test_a_routing_graph_round_trips_to_the_same_entries() -> None:
    entries = _entries()
    graph = graph_from_routing_entries(entries, as_of=AS_OF, border_router_key=BR)
    assert parent_view(graph) == entries


def test_a_border_router_the_graph_named_without_an_address_leaves_its_first_tier_parentless() -> None:
    """The mock tree lists no border router and its first tier with no parent; the view keeps it so."""
    entries = [
        TopologyEntry(node_ipv6="wp_000", is_leaf=False, parent_ipv6_addrs=[]),
        TopologyEntry(node_ipv6="wp_001", is_leaf=True, parent_ipv6_addrs=["wp_000"]),
    ]
    graph = graph_from_routing_entries(entries, as_of=AS_OF, border_router_key="mock-border-router")
    assert parent_view(graph) == entries


def test_a_parent_that_is_not_an_entry_keeps_its_address_and_gets_no_entry() -> None:
    entries = [TopologyEntry(node_ipv6="fd12:3456::a", is_leaf=False, parent_ipv6_addrs=["fd12:3456::99"])]
    graph = graph_from_routing_entries(entries, as_of=AS_OF, border_router_key=None)
    assert parent_view(graph) == entries


def _node(key: str, role: str = "router") -> NodeRecord:
    return NodeRecord(key=key, role=role, addresses=(f"fd00::{key}",))  # type: ignore[arg-type]


def _uplink(src: str, dst: str, *, kind: str = "route", seen: int = 0, preference: int = 0) -> Edge:
    return Edge(src=src, dst=dst, kind=kind, observed_at=AS_OF - timedelta(seconds=seen), preference=preference)  # type: ignore[arg-type]


def _graph(nodes: list[NodeRecord], edges: list[Edge]) -> MeshGraph:
    return MeshGraph(nodes=tuple(nodes), edges=tuple(edges), as_of=AS_OF, complete=True, border_router_key="b")


def test_nodes_keyed_by_eui64_are_named_by_address_and_route_edges_are_uplinks() -> None:
    graph = _graph(
        [_node("b", "border_router"), _node("1"), _node("2", "leaf")],
        [_uplink("1", "b"), _uplink("2", "1", kind="parent"), _uplink("1", "2", kind="neighbor")],
    )
    assert parent_view(graph) == [
        TopologyEntry(node_ipv6="fd00::b", is_leaf=False, parent_ipv6_addrs=[]),
        TopologyEntry(node_ipv6="fd00::1", is_leaf=False, parent_ipv6_addrs=["fd00::b"]),
        TopologyEntry(node_ipv6="fd00::2", is_leaf=True, parent_ipv6_addrs=["fd00::1"]),
    ]


def test_parents_follow_preference_not_edge_order() -> None:
    graph = _graph(
        [_node("b", "border_router"), _node("1"), _node("2")],
        [_uplink("2", "b", kind="parent", preference=1), _uplink("2", "1", kind="parent", preference=0)],
    )
    assert parent_view(graph)[2].parent_ipv6_addrs == ["fd00::1", "fd00::b"]


def test_a_node_without_an_address_has_no_entry() -> None:
    graph = _graph([_node("b", "border_router"), NodeRecord(key="ghost", role="unknown")], [])
    assert [e.node_ipv6 for e in parent_view(graph)] == ["fd00::b"]


def test_a_loop_is_broken_at_its_stalest_uplink() -> None:
    """A graph assembled router by router can hold a loop no single instant had.

    Followed as parents, a loop never reaches the border router, so rollout
    depth would leave every node on it unordered. The uplink seen longest ago
    is the least trustworthy claim; dropping it hangs its node off the border
    router and the rest of the loop off that node.
    """
    graph = _graph(
        [_node("b", "border_router"), _node("1"), _node("2"), _node("3"), _node("4", "leaf")],
        [
            _uplink("1", "2", seen=10),
            _uplink("2", "3", seen=90),
            _uplink("3", "1", seen=30),
            _uplink("4", "3", kind="parent"),
        ],
    )
    parents = {e.node_ipv6: e.parent_ipv6_addrs for e in parent_view(graph)}
    assert parents["fd00::2"] == []
    assert parents["fd00::1"] == ["fd00::2"]
    assert parents["fd00::3"] == ["fd00::1"]
    depths = compute_node_depths(parent_view(graph), {n: f"fd00::{n}" for n in ("1", "2", "3", "4")})
    assert depths == {"2": 0, "1": 1, "3": 2, "4": 3}


def test_a_node_whose_uplink_is_itself_is_parentless() -> None:
    graph = _graph([_node("b", "border_router"), _node("1")], [_uplink("1", "1")])
    assert parent_view(graph)[1].parent_ipv6_addrs == []
