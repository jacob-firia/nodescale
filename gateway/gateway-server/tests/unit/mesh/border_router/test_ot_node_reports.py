# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A Thread node's own report of its uplink, merged into the graph.

A node reports where it sits on every poll (the ``thrdnet`` feature set): its
RLOC16, extended address and role, and its uplink with the path cost, average
RSSI and link margin it measures. That report is fresher than the ot-ctl sweep
and is the node's actual routing decision, so it wins over what the gateway
derived — as long as it still describes the node (its RLOC16 has not been
reassigned since) and is either current (at most a minute older than the
gateway's own tables) or not older than what it would replace.

The fixture mesh is ``test_ot_topology``'s: the gateway is router 61
(``0xf400``); routers 5 (``0x1400``) and 62 (``0xf800``) link to it; child
``0xf402`` hangs off the gateway.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from src.mesh.border_router.contract import parent_view
from src.mesh.border_router.node_reports import NodeUplinkReport, uplink_report_from_twin, uplink_reports_from_nodes
from src.mesh.border_router.ot_topology import build_mesh_graph

from .test_ot_topology import GW_EUI64, GW_MLEID, LOCAL_AT, full_sweep, local_view

pytestmark = pytest.mark.unit

REPORT_AT = LOCAL_AT + timedelta(seconds=20)
CHILD_EUI64 = "18b4300000000003"
R5_EUI64 = "18b4300000000004"


def child_report(**overrides: object) -> NodeUplinkReport:
    fields: dict[str, object] = {
        "eui64": CHILD_EUI64,
        "rloc16": 0xF402,
        "ext_addr": "be4eda99e6174317",
        "role": "child",
        "up_rloc16": 0xF400,
        "up_ext_addr": "e257f89ffc7f2014",
        "path_cost": 1,
        "rssi_dbm": -31.0,
        "link_margin_db": 64.0,
        "observed_at": REPORT_AT,
    }
    fields.update(overrides)
    return NodeUplinkReport(**fields)  # type: ignore[arg-type]


def router5_report(**overrides: object) -> NodeUplinkReport:
    fields: dict[str, object] = {
        "eui64": R5_EUI64,
        "rloc16": 0x1400,
        "ext_addr": "f24a0384c84a87f2",
        "role": "router",
        "up_rloc16": 0xF800,
        "up_ext_addr": "c223e8e91a1d6521",
        "path_cost": 2,
        "rssi_dbm": -58.0,
        "link_margin_db": 37.0,
        "observed_at": REPORT_AT,
    }
    fields.update(overrides)
    return NodeUplinkReport(**fields)  # type: ignore[arg-type]


def uplink(graph, src: str):
    (found,) = [e for e in graph.edges if e.src == src and e.kind in ("parent", "route")]
    return found


def test_a_childs_report_becomes_its_node_reported_uplink() -> None:
    graph = build_mesh_graph(local_view(), None, (child_report(),))
    # The report names the node's EUI-64, so the child is keyed as the
    # registry knows it even before any sweep.
    assert CHILD_EUI64 in {n.key for n in graph.nodes}
    e = uplink(graph, CHILD_EUI64)
    assert (e.dst, e.kind, e.source) == (GW_EUI64, "parent", "node_reported")
    assert e.observed_at == REPORT_AT
    assert (e.link_margin_db, e.rssi_dbm, e.path_cost) == (64.0, -31.0, 1)
    # The gateway's own reading of the link is kept beside the node's.
    assert e.lq_out == 3
    # Each end's RSSI stays its own: the child hearing the gateway, the
    # gateway's neighbour table hearing the child.
    assert e.rssi_in_dbm == -31.0
    assert e.rssi_out_dbm is not None


def test_a_routers_report_wins_over_the_uplink_the_gateway_derived() -> None:
    derived = build_mesh_graph(local_view(), full_sweep())
    r5 = next(n.key for n in derived.nodes if n.native_id == "0x1400")
    r62 = next(n.key for n in derived.nodes if n.native_id == "0xf800")
    assert uplink(derived, r5).dst == GW_EUI64

    graph = build_mesh_graph(local_view(), full_sweep(), (router5_report(),))
    e = uplink(graph, r5)
    assert (e.dst, e.kind, e.source, e.path_cost) == (r62, "route", "node_reported", 2)
    # No spare-link edge duplicates the reported uplink.
    assert not [x for x in graph.edges if x.kind == "neighbor" and {x.src, x.dst} == {r5, r62}]
    # The parent-pointer view (rollout depth, Ring 3) follows the report.
    by_node = {p.node_ipv6: p.parent_ipv6_addrs for p in parent_view(graph)}
    r5_addr = next(n.addresses[0] for n in graph.nodes if n.key == r5)
    r62_addr = next(n.addresses[0] for n in graph.nodes if n.key == r62)
    assert by_node[r5_addr] == [r62_addr]


def test_a_current_report_wins_over_the_gateways_own_tables() -> None:
    # The gateway reads its tables when the graph is drawn, so a report — as
    # fresh as the node's last poll — is always a little older than them. It
    # still wins while it is current: the node's report is the primary source
    # for its uplink, and the tables only fill in what no node reports.
    graph = build_mesh_graph(local_view(), None, (child_report(observed_at=LOCAL_AT - timedelta(seconds=10)),))
    e = uplink(graph, CHILD_EUI64)
    assert (e.source, e.link_margin_db) == ("node_reported", 64.0)
    assert e.observed_at == LOCAL_AT - timedelta(seconds=10)


def test_a_current_router_report_wins_over_the_gateways_next_hop() -> None:
    graph = build_mesh_graph(
        local_view(),
        None,
        (router5_report(up_rloc16=0xF400, up_ext_addr=None, observed_at=LOCAL_AT - timedelta(seconds=10)),),
    )
    e = uplink(graph, R5_EUI64)
    assert (e.dst, e.source, e.link_margin_db) == (GW_EUI64, "node_reported", 37.0)


def test_a_report_older_than_what_the_gateway_saw_loses() -> None:
    graph = build_mesh_graph(local_view(), None, (child_report(observed_at=LOCAL_AT - timedelta(minutes=5)),))
    e = next(x for x in graph.edges if x.kind == "parent")
    assert e.source == "border_router"
    assert e.observed_at == LOCAL_AT


def test_a_report_from_before_its_rloc16_was_reassigned_is_ignored() -> None:
    # The child table holds 0xf402 with another extended address: the RLOC16
    # now belongs to some other device, so the report no longer describes it.
    graph = build_mesh_graph(local_view(), None, (child_report(ext_addr="0102030405060708"),))
    assert CHILD_EUI64 not in {n.key for n in graph.nodes}
    assert all(e.source != "node_reported" for e in graph.edges)


def test_a_report_naming_another_eui64_than_the_sweep_is_ignored() -> None:
    # The network-diagnostic answer is the node's own factory address; a
    # report that disagrees with it is not this node's.
    graph = build_mesh_graph(local_view(), full_sweep(), (child_report(eui64="00124b0000000abc"),))
    assert "00124b0000000abc" not in {n.key for n in graph.nodes}
    assert uplink(graph, CHILD_EUI64).source != "node_reported"


def test_a_report_agreeing_with_the_sweep_wins_over_it() -> None:
    graph = build_mesh_graph(local_view(), full_sweep(), (child_report(),))
    assert uplink(graph, CHILD_EUI64).source == "node_reported"


def test_an_uplink_the_graph_does_not_know_is_ignored() -> None:
    graph = build_mesh_graph(local_view(), None, (child_report(up_rloc16=0x5000),))
    e = uplink(graph, CHILD_EUI64)
    assert (e.dst, e.source) == (GW_EUI64, "border_router")


@pytest.mark.parametrize("role", ["detached", "disabled"])
def test_a_node_off_the_mesh_reports_nothing(role: str) -> None:
    graph = build_mesh_graph(local_view(), None, (child_report(role=role),))
    assert all(e.source != "node_reported" for e in graph.edges)


def test_a_report_without_an_uplink_keeps_the_derived_one() -> None:
    graph = build_mesh_graph(local_view(), None, (child_report(up_rloc16=None),))
    e = uplink(graph, CHILD_EUI64)
    assert e.source == "border_router"


def test_a_child_of_another_router_appears_before_any_sweep() -> None:
    report = child_report(eui64="00124b0000001401", rloc16=0x1401, ext_addr="aa00000000001401", up_rloc16=0x1400)
    graph = build_mesh_graph(local_view(), None, (report,))
    e = uplink(graph, "00124b0000001401")
    r5 = next(n.key for n in graph.nodes if n.native_id == "0x1400")
    assert (e.dst, e.kind, e.source) == (r5, "parent", "node_reported")
    assert {n.key: n.role for n in graph.nodes}["00124b0000001401"] == "leaf"


def test_the_gateways_own_address_stays_its_ml_eid() -> None:
    graph = build_mesh_graph(local_view(), None, (child_report(),))
    gw = next(n for n in graph.nodes if n.key == GW_EUI64)
    assert gw.addresses[0] == GW_MLEID


# -- from the node's twin -----------------------------------------------------


THRDNET = {
    "rloc16": 0xF402,
    "extAddr": 0xBE4EDA99E6174317,
    "role": 2,
    "upRloc16": 0xF400,
    "upExtAddr": 0xE257F89FFC7F2014,
    "pathCost": 1,
    "upRssi": -31,
    "upMargin": 64,
    "brRloc16": 0xF400,
}


def test_a_twin_becomes_a_report() -> None:
    report = uplink_report_from_twin("18:B4:30:00:00:00:00:03", THRDNET, REPORT_AT.timestamp())
    assert report == child_report()


def test_sentinels_are_absent_readings() -> None:
    twin = {**THRDNET, "upRloc16": 0xFFFE, "upExtAddr": 0, "pathCost": 255, "upRssi": -255, "upMargin": 255}
    report = uplink_report_from_twin("18:B4:30:00:00:00:00:03", twin, REPORT_AT.timestamp())
    assert report is not None
    assert (report.up_rloc16, report.up_ext_addr, report.path_cost, report.rssi_dbm, report.link_margin_db) == (
        None,
        None,
        None,
        None,
        None,
    )


@pytest.mark.parametrize(
    ("mac", "twin", "last_seen"),
    [
        ("18:B4:30:00:00:00:00:03", None, REPORT_AT.timestamp()),  # never reported thrdnet
        ("18:B4:30:00:00:00:00:03", {**THRDNET, "rloc16": 0xFFFE}, REPORT_AT.timestamp()),  # no RLOC16
        ("18:B4:30:00:00:00:00:03", THRDNET, None),  # never polled
        ("not-a-mac", THRDNET, REPORT_AT.timestamp()),
    ],
)
def test_no_report_without_a_usable_twin(mac: str, twin: dict | None, last_seen: float | None) -> None:
    assert uplink_report_from_twin(mac, twin, last_seen) is None


def test_an_unknown_role_value_is_not_a_report() -> None:
    assert uplink_report_from_twin("18:B4:30:00:00:00:00:03", {**THRDNET, "role": 9}, REPORT_AT.timestamp()) is None


class _Connectivity:
    def __init__(self, last_seen: float | None) -> None:
        self.last_seen = last_seen


class _Node:
    def __init__(self, device_id: str, thrdnet: dict | None, last_seen: float | None) -> None:
        self.device_id = device_id
        self.connectivity = _Connectivity(last_seen)
        self._thrdnet = thrdnet

    def get_feature_data(self, name: str) -> dict | None:
        return self._thrdnet if name == "thrdnet" else None


def test_the_fleet_gives_one_report_per_node_that_carries_one() -> None:
    nodes = [
        _Node("18:B4:30:00:00:00:00:03", THRDNET, REPORT_AT.timestamp()),
        _Node("AA:BB:CC:DD:EE:FF:00:11", None, REPORT_AT.timestamp()),  # a Wi-SUN node
    ]
    assert uplink_reports_from_nodes(nodes) == (child_report(),)


def test_reports_are_frozen() -> None:
    with pytest.raises(AttributeError):
        child_report().rloc16 = 1  # type: ignore[misc]
    assert replace(child_report(), rloc16=1).rloc16 == 1
