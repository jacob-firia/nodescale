# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Mapping OpenThread's graph of the mesh onto the generic graph and the parent-pointer graph.

The fixture mesh (see ``test_ot_parsers``): the gateway is the leader, router
61 (``0xf400``); routers 5 (``0x1400``) and 62 (``0xf800``) each have a direct
link to it; child ``0xf402`` hangs off the gateway.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from src.core.firmware.rules.mesh_depth import compute_node_depths
from src.mesh.border_router.contract import parent_view
from src.mesh.border_router.ot_parsers import (
    DiagResponse,
    EnhancedRoute,
    MeshDiagChild,
    MeshDiagRouter,
    RouterRow,
    parse_child_table,
    parse_meshdiag_topology,
    parse_neighbor_table,
    parse_netdiag,
    parse_router_table,
)
from src.mesh.border_router.ot_topology import LocalView, SweepView, build_mesh_graph

from .test_ot_parsers import fixture

pytestmark = pytest.mark.unit

LOCAL_AT = datetime(2026, 9, 22, 12, 0, 10, tzinfo=UTC)
SWEEP_AT = datetime(2026, 9, 22, 12, 0, 0, tzinfo=UTC)
PREFIX = "fdde:ad00:beef:0::/64"
GW_EUI64 = "18b4300000000001"
GW_MLEID = "fdde:ad00:beef:0:8b6d:392c:34c0:cb1f"


def local_view(**overrides: object) -> LocalView:
    fields: dict[str, object] = {
        "rloc16": 0xF400,
        "ext_addr": "e257f89ffc7f2014",
        "eui64": GW_EUI64,
        "ml_eid": GW_MLEID,
        "mesh_local_prefix": PREFIX,
        "routers": tuple(parse_router_table(fixture("router_table"))),
        "children": tuple(parse_child_table(fixture("child_table"))),
        "neighbors": tuple(parse_neighbor_table(fixture("neighbor_table"))),
        "observed_at": LOCAL_AT,
    }
    fields.update(overrides)
    return LocalView(**fields)  # type: ignore[arg-type]


def full_sweep() -> SweepView:
    return SweepView(
        routers=tuple(parse_meshdiag_topology(fixture("meshdiag_topology_ip6_children"))),
        diagnostics=tuple(parse_netdiag(fixture("networkdiagnostic_get_multicast"))),
        observed_at=SWEEP_AT,
        timed_out=False,
    )


def edges_of(graph) -> set[tuple[str, str, str]]:
    """The uplink edges; router-to-router ``neighbor`` links are tested on their own."""
    return {(e.src, e.dst, e.kind) for e in graph.edges if e.kind != "neighbor"}


def edge(graph, src: str, kind: str = "route"):
    (found,) = [e for e in graph.edges if e.src == src and e.kind == kind]
    return found


def parent_of(graph) -> dict[str, list[str]]:
    """The parent-pointer graph every adapter derives from its graph."""
    return {e.node_ipv6: e.parent_ipv6_addrs for e in parent_view(graph)}


# -- local tables only (no sweep yet) ----------------------------------------


def test_local_tables_alone_give_the_gateways_neighbourhood() -> None:
    graph = build_mesh_graph(local_view(), None)
    r5, r62, child = "fdde:ad00:beef::ff:fe00:1400", "fdde:ad00:beef::ff:fe00:f800", "fdde:ad00:beef::ff:fe00:f402"
    assert graph.border_router_key == GW_EUI64
    roles = {n.key: n.role for n in graph.nodes}
    assert roles == {GW_EUI64: "border_router", r5: "router", r62: "router", child: "leaf"}
    assert edges_of(graph) == {(r5, GW_EUI64, "route"), (r62, GW_EUI64, "route"), (child, GW_EUI64, "parent")}
    assert {e.observed_at for e in graph.edges} == {LOCAL_AT}
    assert graph.as_of == LOCAL_AT
    assert graph.complete is False
    native = {n.key: n.native_id for n in graph.nodes}
    assert native[child] == "0xf402"


def test_local_tables_alone_still_give_a_parent_pointer_view() -> None:
    graph = build_mesh_graph(local_view(), None)
    assert parent_of(graph) == {
        GW_MLEID: [],
        "fdde:ad00:beef::ff:fe00:1400": [GW_MLEID],
        "fdde:ad00:beef::ff:fe00:f800": [GW_MLEID],
        "fdde:ad00:beef::ff:fe00:f402": [GW_MLEID],
    }
    leaf = {e.node_ipv6: e.is_leaf for e in parent_view(graph)}
    assert leaf["fdde:ad00:beef::ff:fe00:f402"] is True
    assert leaf["fdde:ad00:beef::ff:fe00:1400"] is False


def test_a_router_the_gateway_has_no_link_to_hangs_off_its_next_hop() -> None:
    routers = (
        RouterRow(61, 0xF400, None, 0, 0, 0, 0, "e257f89ffc7f2014", link=False),
        RouterRow(5, 0x1400, None, 0, 3, 3, 4, "f24a0384c84a87f2", link=True),
        RouterRow(9, 0x2400, 5, 1, 0, 0, 9, "0a0b0c0d0e0f1011", link=False),
    )
    graph = build_mesh_graph(local_view(routers=routers, children=(), neighbors=()), None)
    assert ("fdde:ad00:beef::ff:fe00:2400", "fdde:ad00:beef::ff:fe00:1400", "route") in edges_of(graph)


# -- with a sweep ------------------------------------------------------------


def test_a_sweep_keys_every_node_by_eui64_and_names_it_by_its_ml_eid() -> None:
    graph = build_mesh_graph(local_view(), full_sweep())
    nodes = {n.key: n for n in graph.nodes}
    assert set(nodes) == {GW_EUI64, "18b4300000000004", "18b4300000000002", "18b4300000000003"}
    assert nodes["18b4300000000004"].addresses[0] == "fdde:ad00:beef:0:5f3e:d699:6d0d:729b"
    assert nodes["18b4300000000004"].eui64 == "18b4300000000004"
    assert nodes["18b4300000000003"].role == "leaf"
    assert edges_of(graph) == {
        ("18b4300000000004", GW_EUI64, "route"),
        ("18b4300000000002", GW_EUI64, "route"),
        ("18b4300000000003", GW_EUI64, "parent"),
    }
    assert graph.complete is True
    assert graph.unreachable == ()
    assert parent_of(graph) == {
        GW_MLEID: [],
        "fdde:ad00:beef:0:5f3e:d699:6d0d:729b": [GW_MLEID],
        "fdde:ad00:beef:0:11b4:d905:a38d:45b7": [GW_MLEID],
        "fdde:ad00:beef:0:12a1:758:a86e:760d": [GW_MLEID],
    }


def test_edges_carry_when_each_was_seen() -> None:
    graph = build_mesh_graph(local_view(), full_sweep())
    seen = {(e.src, e.kind): e.observed_at for e in graph.edges}
    assert seen[("18b4300000000004", "route")] == SWEEP_AT
    # The gateway's own children come from its live child table, not the sweep.
    assert seen[("18b4300000000003", "parent")] == LOCAL_AT


def test_the_gateway_address_is_never_taken_for_a_nodes_ml_eid() -> None:
    """Locator addresses (RLOC, ALOC) and the gateway's pinned address are not an ML-EID."""
    graph = build_mesh_graph(local_view(), full_sweep())
    addresses = {a for n in graph.nodes for a in n.addresses[:1]}
    assert "fdde:ad00:beef::1" not in addresses
    assert "fdde:ad00:beef::ff:fe00:fc00" not in addresses


def test_a_sweep_that_timed_out_is_incomplete_and_names_who_did_not_answer() -> None:
    sweep = SweepView(
        routers=tuple(parse_meshdiag_topology(fixture("meshdiag_topology_children_timeout"))),
        diagnostics=(),
        observed_at=SWEEP_AT,
        timed_out=True,
    )
    graph = build_mesh_graph(local_view(), sweep)
    assert graph.complete is False
    assert graph.unreachable == ("fdde:ad00:beef::ff:fe00:1400",)
    # Still in the graph, from the gateway's own router table.
    assert "fdde:ad00:beef::ff:fe00:1400" in {n.key for n in graph.nodes}


def test_a_router_that_left_since_the_sweep_is_dropped() -> None:
    routers = tuple(r for r in parse_router_table(fixture("router_table")) if r.router_id != 5)
    graph = build_mesh_graph(local_view(routers=routers), full_sweep())
    assert "18b4300000000004" not in {n.key for n in graph.nodes}


def test_children_of_other_routers_come_from_the_sweep() -> None:
    routers = list(parse_meshdiag_topology(fixture("meshdiag_topology_ip6_children")))
    routers[2] = MeshDiagRouter(
        router_id=62,
        rloc16=0xF800,
        ext_addr="c223e8e91a1d6521",
        version=5,
        is_self=False,
        is_leader=False,
        is_border_router=False,
        links={5: 3, 61: 3},
        children=(MeshDiagChild(rloc16=0xF801, lq=2, mode="rn"),),
    )
    sweep = SweepView(routers=tuple(routers), diagnostics=(), observed_at=SWEEP_AT, timed_out=False)
    graph = build_mesh_graph(local_view(), sweep)
    assert ("fdde:ad00:beef::ff:fe00:f801", "fdde:ad00:beef::ff:fe00:f800", "parent") in edges_of(graph)
    assert parent_of(graph)["fdde:ad00:beef::ff:fe00:f801"] == ["fdde:ad00:beef::ff:fe00:f800"]


# -- uplinks -----------------------------------------------------------------


def _chain(enh_for_9: tuple[EnhancedRoute, ...] | None) -> tuple[LocalView, SweepView]:
    """Gateway 61 -- router 5 -- router 9, with 9 out of the gateway's range."""
    routers = (
        RouterRow(5, 0x1400, None, 0, 3, 3, 4, "f24a0384c84a87f2", link=True),
        RouterRow(9, 0x2400, 5, 1, 0, 0, 9, "0a0b0c0d0e0f1011", link=False),
        RouterRow(61, 0xF400, None, 0, 0, 0, 0, "e257f89ffc7f2014", link=False),
    )

    def md(rid: int, rloc: int, ext: str, links: dict[int, int], *, me: bool = False) -> MeshDiagRouter:
        return MeshDiagRouter(rid, rloc, ext, 5, me, me, False, links)

    sweep_routers = (
        md(61, 0xF400, "e257f89ffc7f2014", {5: 3}, me=True),
        md(5, 0x1400, "f24a0384c84a87f2", {61: 3, 9: 2}),
        md(9, 0x2400, "0a0b0c0d0e0f1011", {5: 2}),
    )
    diag: tuple[DiagResponse, ...] = ()
    if enh_for_9 is not None:
        diag = (
            DiagResponse(
                source="fdde:ad00:beef::ff:fe00:2400",
                ext_addr="0a0b0c0d0e0f1011",
                rloc16=0x2400,
                eui64="18b4300000000009",
                enhanced_route=enh_for_9,
            ),
        )
    local = local_view(routers=routers, children=(), neighbors=())
    return local, SweepView(routers=sweep_routers, diagnostics=diag, observed_at=SWEEP_AT, timed_out=False)


def test_a_router_hangs_off_the_next_hop_it_reports() -> None:
    enh = (
        EnhancedRoute(5, False, has_link=True, lq_out=2, lq_in=2, next_hop=61, next_hop_cost=1),
        EnhancedRoute(9, True),
        EnhancedRoute(61, False, has_link=False, next_hop=5, next_hop_cost=1),
    )
    graph = build_mesh_graph(*_chain(enh))
    assert ("18b4300000000009", "fdde:ad00:beef::ff:fe00:1400", "route") in edges_of(graph)


def test_a_direct_link_wins_a_tie_with_the_next_hop() -> None:
    """OpenThread forwards through the next hop only when that is strictly cheaper."""
    enh = (
        EnhancedRoute(5, False, has_link=True, lq_out=3, lq_in=3, next_hop=61, next_hop_cost=1),
        EnhancedRoute(61, False, has_link=True, lq_out=2, lq_in=3, next_hop=5, next_hop_cost=0),
    )
    # direct: LQ 2 costs 2; via 5: 0 + LQ 3 (1) = 1 < 2, so via wins here ...
    graph = build_mesh_graph(*_chain(enh))
    assert ("18b4300000000009", "fdde:ad00:beef::ff:fe00:1400", "route") in edges_of(graph)
    # ... and with the via path costing the same as the direct link, direct wins.
    enh_tie = (enh[0], EnhancedRoute(61, False, has_link=True, lq_out=2, lq_in=3, next_hop=5, next_hop_cost=1))
    graph = build_mesh_graph(*_chain(enh_tie))
    assert ("18b4300000000009", GW_EUI64, "route") in edges_of(graph)


def test_without_its_own_route_report_a_router_takes_the_cheapest_path_through_heard_links() -> None:
    graph = build_mesh_graph(*_chain(None))
    assert ("fdde:ad00:beef::ff:fe00:2400", "fdde:ad00:beef::ff:fe00:1400", "route") in edges_of(graph)


def test_depth_follows_the_uplinks() -> None:
    graph = build_mesh_graph(*_chain(None))
    depths = compute_node_depths(
        parent_view(graph),
        {"near": "fdde:ad00:beef::ff:fe00:1400", "far": "fdde:ad00:beef::ff:fe00:2400"},
    )
    assert depths["far"] == depths["near"] + 1


def test_an_empty_mesh_is_just_the_gateway_and_never_complete() -> None:
    graph = build_mesh_graph(local_view(routers=(), children=(), neighbors=()), None)
    assert [n.key for n in graph.nodes] == [GW_EUI64]
    assert graph.edges == ()
    assert graph.complete is False


def test_a_stale_sweep_does_not_make_the_graph_older_than_the_local_read() -> None:
    sweep = full_sweep()
    later = local_view(observed_at=SWEEP_AT + timedelta(minutes=5))
    assert build_mesh_graph(later, sweep).as_of == SWEEP_AT + timedelta(minutes=5)


# -- link quality on the edges -------------------------------------------------


def test_a_gateway_neighbours_uplink_carries_the_gateways_own_readings() -> None:
    """Router 5 and child 0xf402 reach the gateway directly, so its tables hold their links.

    The router table's LQ In is what the gateway hears from the router — the
    uplink's outbound quality from the router's side.
    """
    graph = build_mesh_graph(local_view(), None)
    router = edge(graph, "fdde:ad00:beef::ff:fe00:1400")
    assert (router.lq_out, router.lq_in, router.rssi_dbm) == (3, 3, -20)
    # The neighbour table's RSSI is the gateway hearing the router.
    assert (router.rssi_out_dbm, router.rssi_in_dbm) == (-20, None)
    assert router.source == "border_router"
    assert router.path_cost == 1
    child = edge(graph, "fdde:ad00:beef::ff:fe00:f402", "parent")
    assert (child.lq_out, child.lq_in, child.rssi_dbm) == (3, None, -20)
    assert child.source == "border_router"
    assert child.path_cost == 1


def test_no_link_margin_is_invented() -> None:
    """ot-ctl's tables carry no link margin; only a node that reports one gives one."""
    graph = build_mesh_graph(local_view(), full_sweep())
    assert {e.link_margin_db for e in graph.edges} == {None}


def test_an_rssi_the_radio_never_measured_is_absent() -> None:
    """OpenThread prints 127 (``OT_RADIO_RSSI_INVALID``) for a neighbour with no samples."""
    neighbors = tuple(
        replace(n, avg_rssi=127) if n.rloc16 == 0x1400 else n for n in parse_neighbor_table(fixture("neighbor_table"))
    )
    graph = build_mesh_graph(local_view(neighbors=neighbors), None)
    assert edge(graph, "fdde:ad00:beef::ff:fe00:1400").rssi_dbm is None


def test_a_reported_uplink_carries_the_sweeps_link_quality_and_the_reported_cost() -> None:
    enh = (
        EnhancedRoute(5, False, has_link=True, lq_out=2, lq_in=2, next_hop=61, next_hop_cost=1),
        EnhancedRoute(9, True),
        EnhancedRoute(61, False, has_link=False, next_hop=5, next_hop_cost=1),
    )
    graph = build_mesh_graph(*_chain(enh))
    uplink = edge(graph, "18b4300000000009")
    assert (uplink.lq_out, uplink.lq_in) == (2, 2)
    assert uplink.source == "sweep"
    assert uplink.observed_at == SWEEP_AT
    # The next hop's own cost to the gateway (1) plus the LQ 2 link to it (2).
    assert uplink.path_cost == 3
    assert uplink.rssi_dbm is None


def test_an_uplink_through_heard_links_costs_its_shortest_path() -> None:
    graph = build_mesh_graph(*_chain(None))
    uplink = edge(graph, "fdde:ad00:beef::ff:fe00:2400")
    assert uplink.source == "sweep"
    assert uplink.path_cost == 3


def test_an_uplink_from_the_gateways_next_hop_alone_is_the_border_routers_view() -> None:
    routers = (
        RouterRow(61, 0xF400, None, 0, 0, 0, 0, "e257f89ffc7f2014", link=False),
        RouterRow(5, 0x1400, None, 0, 3, 3, 4, "f24a0384c84a87f2", link=True),
        RouterRow(9, 0x2400, 5, 1, 0, 0, 9, "0a0b0c0d0e0f1011", link=False),
    )
    graph = build_mesh_graph(local_view(routers=routers, children=(), neighbors=()), None)
    uplink = edge(graph, "fdde:ad00:beef::ff:fe00:2400")
    assert uplink.source == "border_router"
    assert (uplink.lq_out, uplink.lq_in) == (None, None)


def test_a_swept_child_carries_its_parents_reading_and_cost() -> None:
    routers = list(parse_meshdiag_topology(fixture("meshdiag_topology_ip6_children")))
    routers[2] = replace(
        routers[2],
        children=(MeshDiagChild(rloc16=0xF801, lq=2, mode="rn"), MeshDiagChild(rloc16=0xF802, lq=0, mode="-")),
    )
    sweep = SweepView(routers=tuple(routers), diagnostics=(), observed_at=SWEEP_AT, timed_out=False)
    graph = build_mesh_graph(local_view(), sweep)
    child = edge(graph, "fdde:ad00:beef::ff:fe00:f801", "parent")
    assert (child.lq_out, child.source, child.observed_at) == (2, "sweep", SWEEP_AT)
    assert child.path_cost == 1 + 2
    # meshdiag prints lq:0 for a child whose link it has not measured.
    assert edge(graph, "fdde:ad00:beef::ff:fe00:f802", "parent").lq_out is None


def test_router_links_that_are_not_uplinks_are_neighbor_edges() -> None:
    """Routers 5 and 62 hear each other; neither routes through the other, so it is a spare link."""
    graph = build_mesh_graph(local_view(), full_sweep())
    neighbors = [e for e in graph.edges if e.kind == "neighbor"]
    assert [({e.src, e.dst}, e.lq_out, e.lq_in, e.source) for e in neighbors] == [
        ({"18b4300000000004", "18b4300000000002"}, 3, 3, "sweep")
    ]
    assert neighbors[0].observed_at == SWEEP_AT


def test_without_a_sweep_there_are_no_neighbor_edges_the_gateway_is_not_on() -> None:
    graph = build_mesh_graph(local_view(), None)
    assert [e for e in graph.edges if e.kind == "neighbor"] == []


def test_a_sweep_that_saw_the_gateway_as_a_child_does_not_copy_it() -> None:
    """Re-attaching, the gateway is briefly a child; a sweep from then lists it under its parent.

    Copied, the gateway's EUI-64 would come out twice after a reboot, as the
    border router and as an unplaced leaf, and the map would draw neither link.
    """
    sweep = full_sweep()
    live = {row.router_id for row in local_view().routers}
    parent = next(r for r in sweep.routers if not r.is_self and r.router_id in live)
    me = MeshDiagChild(rloc16=parent.rloc16 | 0x3F, lq=3, mode="rdn", is_self=True)
    routers = tuple(replace(r, children=(*r.children, me)) if r is parent else r for r in sweep.routers)
    graph = build_mesh_graph(local_view(), replace(sweep, routers=routers))
    keys = [n.key for n in graph.nodes]
    assert len(keys) == len(set(keys))
    assert all(e.src != e.dst for e in graph.edges)
    assert parent.rloc16 | 0x3F not in {int(n.native_id, 16) for n in graph.nodes if n.native_id}
