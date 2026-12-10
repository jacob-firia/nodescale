# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Parsers for ot-ctl output, pinned against output captured from a live ot-daemon.

The fixtures in ``ot_fixtures/`` were captured from ``ot-daemon`` at the
OpenThread commit ``deploy/openthread/Dockerfile`` pins (5c8c318), driving a
simulated RCP with three simulated nodes joined: routers 5 (``0x1400``) and 62
(``0xf800``), and child ``0xf402`` under the daemon, which is the leader
(router 61, ``0xf400``). Taken with ``docker exec <container> ot-ctl <command>``,
line endings normalised. ``meshdiag_topology_children_timeout.txt`` was taken
after router 5's process was killed and before the leader aged it out. The
network key in ``dataset_active.txt`` is OpenThread's documented example key.

Formats per OpenThread's CLI sources: ``src/cli/cli.cpp`` (state, rloc16,
extaddr, eui64, ipaddr, the router/child/neighbor tables, networkdiagnostic),
``src/cli/cli_mesh_diag.cpp`` (meshdiag), ``src/cli/cli_dataset.cpp``
(dataset), ``src/cli/cli_utils.cpp`` (table layout). Recapture when the pin moves.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.mesh.border_router.ot_parsers import (
    EnhancedRoute,
    MeshDiagChild,
    OtParseError,
    is_router_rloc16,
    parse_child_table,
    parse_dataset,
    parse_dataset_tlvs,
    parse_hex64,
    parse_ipaddrs,
    parse_meshdiag_topology,
    parse_neighbor_table,
    parse_netdiag,
    parse_rloc16,
    parse_router_table,
    parse_state,
    parse_table,
    router_id_of,
)

pytestmark = pytest.mark.unit

_FIXTURES = Path(__file__).parent / "ot_fixtures"


def fixture(name: str) -> tuple[str, ...]:
    """A capture's output lines as ``OtCtlClient`` returns them: no closing Done/Error."""
    lines = (_FIXTURES / f"{name}.txt").read_text().splitlines()
    return tuple(line for line in lines if not line.startswith(("Done", "Error ")))


def test_scalars() -> None:
    assert parse_state(fixture("state")) == "leader"
    assert parse_rloc16(fixture("rloc16")) == 0xF400
    assert parse_hex64(fixture("extaddr"), "extaddr") == "e257f89ffc7f2014"
    assert parse_hex64(fixture("eui64"), "eui64") == "18b4300000000001"
    assert parse_ipaddrs(fixture("ipaddr_mleid")) == ["fdde:ad00:beef:0:8b6d:392c:34c0:cb1f"]


def test_ipaddr_lists_every_address_uncompressed() -> None:
    """OpenThread prints addresses without :: compression; callers must canonicalise."""
    addrs = parse_ipaddrs(fixture("ipaddr"))
    assert "fdde:ad00:beef:0:0:0:0:1" in addrs
    assert len(addrs) == 5


def test_a_scalar_command_with_unexpected_output_is_refused() -> None:
    with pytest.raises(OtParseError):
        parse_state([])
    with pytest.raises(OtParseError):
        parse_rloc16(["zz"])
    with pytest.raises(OtParseError):
        parse_hex64(["e257f89f"], "extaddr")


def test_router_ids() -> None:
    assert router_id_of(0xF400) == 61
    assert router_id_of(0xF402) == 61
    assert is_router_rloc16(0xF400)
    assert not is_router_rloc16(0xF402)


def test_dataset_never_carries_the_network_key() -> None:
    dataset = parse_dataset(fixture("dataset_active"))
    assert dataset["Network Name"] == "lab-thread"
    assert dataset["Mesh Local Prefix"] == "fdde:ad00:beef:0::/64"
    assert dataset["Channel"] == "18"
    assert dataset["PAN ID"] == "0xe726"
    assert "Network Key" not in dataset
    assert "00112233445566778899aabbccddeeff" not in repr(dataset)
    assert "PSKc" not in parse_dataset(["PSKc: 0123456789abcdef0123456789abcdef", "Channel: 11"])


def test_tables_are_read_by_header_title() -> None:
    rows = parse_table(fixture("router_table"))
    assert rows[0]["Extended MAC"] == "f24a0384c84a87f2"
    assert set(rows[0]) == {"ID", "RLOC16", "Next Hop", "Path Cost", "LQ In", "LQ Out", "Age", "Extended MAC", "Link"}


def test_a_reordered_table_still_parses() -> None:
    """A release that moves or adds a column must not shift values into the wrong field."""
    lines = [
        "| RLOC16 | ID | Extended MAC     | Link | Next Hop | Path Cost | LQ In | LQ Out | Age | New |",
        "+--------+----+------------------+------+----------+-----------+-------+--------+-----+-----+",
        "| 0x1400 |  5 | f24a0384c84a87f2 |    1 |       62 |         1 |     3 |      2 |   4 |   x |",
    ]
    (row,) = parse_router_table(lines)
    assert (row.router_id, row.rloc16, row.lq_out, row.link) == (5, 0x1400, 2, True)


def test_a_ragged_table_row_is_refused() -> None:
    with pytest.raises(OtParseError, match="cells"):
        parse_table(["| A | B |", "+---+---+", "| 1 |"])


def test_router_table() -> None:
    rows = {row.router_id: row for row in parse_router_table(fixture("router_table"))}
    assert set(rows) == {5, 61, 62}
    own = rows[61]
    assert (own.rloc16, own.next_hop, own.link) == (0xF400, None, False)
    five = rows[5]
    assert (five.rloc16, five.next_hop, five.path_cost, five.lq_in, five.lq_out, five.link) == (
        0x1400,
        62,
        1,
        3,
        3,
        True,
    )
    assert five.ext_addr == "f24a0384c84a87f2"


def test_child_table() -> None:
    (child,) = parse_child_table(fixture("child_table"))
    assert (child.child_id, child.rloc16, child.timeout, child.lq_in) == (2, 0xF402, 240, 3)
    assert (child.rx_on_when_idle, child.full_thread_device) == (True, True)
    assert child.ext_addr == "be4eda99e6174317"


def test_neighbor_table() -> None:
    rows = parse_neighbor_table(fixture("neighbor_table"))
    assert [(row.is_child, row.rloc16) for row in rows] == [(True, 0xF402), (False, 0x1400), (False, 0xF800)]
    assert rows[1].avg_rssi == -20
    assert rows[2].ext_addr == "c223e8e91a1d6521"


def test_empty_tables() -> None:
    lines = [
        "| ID  | RLOC16 | Timeout    | Age        | LQ In | C_VN |R|D|N|Ver|CSL|QMsgCnt|Suprvsn| Extended MAC     |",
        "+-----+--------+------------+------------+-------+------+-+-+-+---+---+-------+-------+------------------+",
        "",
    ]
    assert parse_child_table(lines) == []


def test_meshdiag_topology_with_addresses_and_children() -> None:
    routers = {r.router_id: r for r in parse_meshdiag_topology(fixture("meshdiag_topology_ip6_children"))}
    assert set(routers) == {5, 61, 62}
    me = routers[61]
    assert (me.is_self, me.is_leader, me.is_border_router) == (True, True, False)
    assert (me.rloc16, me.ext_addr, me.version) == (0xF400, "e257f89ffc7f2014", 5)
    assert me.links == {5: 3, 62: 3}
    assert "fdde:ad00:beef:0:0:0:0:1" in me.ip6_addrs
    assert me.children == (MeshDiagChild(rloc16=0xF402, lq=3, mode="rdn"),)
    assert routers[5].children == ()
    assert routers[5].ip6_addrs == (
        "fdde:ad00:beef:0:0:ff:fe00:1400",
        "fdde:ad00:beef:0:5f3e:d699:6d0d:729b",
        "fe80:0:0:0:f04a:384:c84a:87f2",
    )
    assert not routers[62].is_self


def test_meshdiag_topology_plain() -> None:
    routers = parse_meshdiag_topology(fixture("meshdiag_topology"))
    assert [(r.router_id, r.links) for r in routers] == [(61, {5: 3, 62: 3}), (5, {61: 3, 62: 3}), (62, {5: 3, 61: 3})]
    assert all(r.children == () and r.ip6_addrs == () for r in routers)


def test_meshdiag_topology_that_timed_out_keeps_the_routers_that_answered() -> None:
    routers = parse_meshdiag_topology(fixture("meshdiag_topology_children_timeout"))
    assert [r.router_id for r in routers] == [61, 62]
    assert routers[0].links == {5: 3, 62: 3}


def test_meshdiag_link_qualities_and_flags() -> None:
    lines = [
        "id:02 rloc16:0x0800 ext-addr:8aa57d2c603fe16c ver:4 - leader - br",
        "   3-links:{ 46 }",
        "   2-links:{ 12 }",
        "   1-links:{ 07 09 }",
        "id:46 rloc16:0xb800 ext-addr:fe109d277e0175cc ver:4 - me - parent",
        "   children:",
        "      rloc16:0xb801 lq:3, mode:rn - me",
        "      rloc16:0xb802 lq:0, mode:-",
    ]
    first, second = parse_meshdiag_topology(lines)
    assert (first.is_leader, first.is_border_router, first.is_self) == (True, True, False)
    assert first.links == {46: 3, 12: 2, 7: 1, 9: 1}
    assert second.is_self
    assert second.children == (
        MeshDiagChild(rloc16=0xB801, lq=3, mode="rn", is_self=True),
        MeshDiagChild(rloc16=0xB802, lq=0, mode="-"),
    )


def test_meshdiag_rejects_output_it_does_not_understand() -> None:
    with pytest.raises(OtParseError, match="before the first router"):
        parse_meshdiag_topology(["   3-links:{ 46 }"])
    with pytest.raises(OtParseError, match="unexpected"):
        parse_meshdiag_topology(["id:02 rloc16:0x0800 ext-addr:8aa57d2c603fe16c ver:4", "   something new"])


def test_network_diagnostic_multicast_answers() -> None:
    responses = {r.rloc16: r for r in parse_netdiag(fixture("networkdiagnostic_get_multicast"))}
    assert set(responses) == {0xF400, 0xF402, 0x1400, 0xF800}
    leader = responses[0xF400]
    assert leader.source == "fdde:ad00:beef:0:0:ff:fe00:f400"
    assert (leader.ext_addr, leader.eui64) == ("e257f89ffc7f2014", "18b4300000000001")
    assert "fdde:ad00:beef:0:8b6d:392c:34c0:cb1f" in leader.ip6_addrs
    assert leader.enhanced_route == (
        EnhancedRoute(router_id=5, is_self=False, has_link=True, lq_out=3, lq_in=3, next_hop=62, next_hop_cost=1),
        EnhancedRoute(router_id=61, is_self=True),
        EnhancedRoute(router_id=62, is_self=False, has_link=True, lq_out=3, lq_in=3, next_hop=5, next_hop_cost=1),
    )
    child = responses[0xF402]
    assert child.eui64 == "18b4300000000003"
    assert child.enhanced_route == ()
    assert child.ip6_addrs[1] == "fdde:ad00:beef:0:12a1:758:a86e:760d"


def test_network_diagnostic_route_without_next_hop_and_unknown_sections() -> None:
    lines = [
        "DIAG_GET.rsp/ans from fdde:ad00:beef:0:0:ff:fe00:1400: 0008f24a",
        "Ext Address: f24a0384c84a87f2",
        "Leader Data:",
        "    PartitionId: 0x6c9c45b1",
        "    - not an address",
        "EnhRoute:",
        "    - RouterId:7  HasLink:no  LinkQualityOut:0 LinkQualityIn:0 NextHop:na NextHopCost:na",
        "Version: 5",
    ]
    (response,) = parse_netdiag(lines)
    assert response.ext_addr == "f24a0384c84a87f2"
    assert response.ip6_addrs == ()
    assert response.enhanced_route == (EnhancedRoute(router_id=7, is_self=False),)


def test_network_diagnostic_rejects_a_route_entry_it_cannot_read() -> None:
    with pytest.raises(OtParseError, match="EnhRoute"):
        parse_netdiag(["DIAG_GET.rsp/ans from ::1: 00", "EnhRoute:", "    - RouterId:7 Something else"])


def test_dataset_tlvs_are_one_line_of_hex_bytes() -> None:
    assert parse_dataset_tlvs(["0E08AABB", ""]) == "0e08aabb"


@pytest.mark.parametrize("lines", [[], ["0e08", "aabb"], ["0e0"], ["0e08zz"]])
def test_dataset_tlvs_refuse_other_output_without_quoting_it(lines: list[str]) -> None:
    with pytest.raises(OtParseError) as raised:
        parse_dataset_tlvs(lines)
    for line in lines:
        if line:
            assert line not in str(raised.value)
