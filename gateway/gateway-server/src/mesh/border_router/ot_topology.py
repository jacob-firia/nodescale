# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""OpenThread's view of the mesh, as the generic graph.

Two inputs, of different cost and freshness:

* ``LocalView`` — what the gateway's own ``ot-daemon`` holds: its router table
  (every router in the partition, and which of them it hears), its child table
  and its neighbour table. Free to read, current, and read on every call.
* ``SweepView`` — what the routers said when asked: ``meshdiag topology`` (each
  router's links and children) and a multicast ``networkdiagnostic get`` (each
  node's EUI-64, addresses and — from routers — its own route toward every other
  router). It costs airtime and seconds, so it is taken only when asked for and
  may be minutes old.

``build_mesh_graph`` merges them. The gateway's router table decides which
routers exist *now*: every router lists every allocated router ID, so a router
the sweep saw that has since released its ID is dropped, and one the sweep did
not reach is still shown (and named ``unreachable``). The sweep only enriches:
identities, other routers' children, and each router's uplink.

**Identity.** A node's key is its EUI-64 — the factory address, reported only by
the network-diagnostic query — when known, else its canonical mesh-local
address. The extended address Thread uses on air is random, and the RLOC16
changes when a node re-attaches, so neither is a key. The address given for a
node first — and so the one the parent-pointer view names it by — is its ML-EID
(the stable mesh-local address a node talks from, so the registry can join on
it), falling back to its RLOC address.

**Uplinks.** Thread routers form a mesh, not a tree, but the depth-ordered
firmware rollout and the site-map overlay read one parent per node
(``contract.parent_view`` derives it from the uplink edges). A child's parent
is exact: the router whose ID its RLOC16 carries. A router's uplink is the
neighbour it forwards gateway-bound traffic through, taken, best first, from:

1. its own Enhanced Route report (network-diagnostic TLV 37) — its actual
   routing decision, computed the way OpenThread does
   (``RouterTable::GetNextHopAndPathCost`` in ``src/core/thread/router_table.cpp``):
   the direct link's cost against the next hop's claimed cost plus the link to
   it, the next hop winning only when strictly cheaper;
2. the cheapest path through the links ``meshdiag`` heard, from the gateway out;
3. the gateway's own next hop toward it — exact for a router two hops out,
   approximate beyond.

So depth on Thread is derived, and the adapter's capabilities say so
(``has_parent_hierarchy=False``).

**Link readings.** Every edge carries what was measured over its link, and
where the edge was learned (``Edge.source``): a link to the gateway is read
from the gateway's own tables (link quality both ways from its router table,
the child's from its child table, average RSSI from its neighbour table); any
other link from what the sweep heard at each end (``meshdiag`` link qualities).
A router's route cost is the one its own report implies, else its shortest
path over the heard links. Router-to-router links that no router routes over
become ``neighbor`` edges — the mesh's spare paths, which a map can offer to
draw. The ``ot-ctl`` tables print no link margin, so only a node's own report
carries one. RSSI is kept per direction as well as merged: the gateway's
neighbour table is the gateway hearing the node (``rssi_out_dbm``), the node's
report is the node hearing its uplink (``rssi_in_dbm``).

**Node reports.** A node carrying the ``thrdnet`` feature set reports its own
uplink on every poll (``node_reports.NodeUplinkReport``): the neighbour it
routes through and the RSSI, link margin and path cost it measures. That is
its actual routing decision and fresher than any sweep, so its uplink edge
becomes ``source="node_reported"`` and carries those readings, keeping the link
quality the gateway's tables or the sweep measured beside them. A report is
used only while it still describes the node — the RLOC16 it names still
belongs to the extended address it names (an RLOC16 is reassigned when a node
re-attaches), and it names no other EUI-64 than the sweep learned. It wins
while it is current (``REPORT_CURRENT_FOR``): the gateway reads its own tables
as it draws, so they are always newer than the last poll, yet they are the
fallback, not the primary source. A report that is no longer current still
wins over an edge learned before it, such as an older sweep's. A report also identifies the
node by EUI-64 before any sweep has, and names a child of another router that
only a sweep would otherwise find. It never adds a router: the gateway's
router table alone decides which routers exist.
"""

from __future__ import annotations

import heapq
import ipaddress
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING

from src.mesh.border_router.contract import Edge, EdgeKind, EdgeSource, MeshGraph, NodeRecord, NodeRole
from src.mesh.border_router.node_reports import ATTACHED_ROLES
from src.mesh.border_router.ot_parsers import is_router_rloc16, router_id_of

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import datetime

    from src.mesh.border_router.node_reports import NodeUplinkReport
    from src.mesh.border_router.ot_parsers import (
        ChildRow,
        DiagResponse,
        EnhancedRoute,
        MeshDiagRouter,
        NeighborRow,
        RouterRow,
    )

#: Thread's link cost per link quality (``CostForLinkQuality``, OpenThread's ``src/core/thread/link_quality.cpp``).
#: Quality 0 is no usable link; 16 is Thread's "unreachable" route cost.
_LINK_COST = {3: 1, 2: 2, 1: 4, 0: 16}
_UNREACHABLE = 16
#: How long a node's report stays current: it wins over the gateway's own tables
#: for this long after the poll that carried it. A node polled on schedule
#: reports every few seconds, and the gateway calls a node offline after 30 s of
#: silence (the default ``offline_timeout``), so a report older than this is
#: from a node that has stopped answering.
REPORT_CURRENT_FOR = timedelta(seconds=60)
#: What OpenThread prints for an average RSSI it has no samples for (``OT_RADIO_RSSI_INVALID``).
_RSSI_INVALID = 127


def _link_cost(lq_a: int, lq_b: int) -> int:
    return _LINK_COST.get(min(lq_a, lq_b), _UNREACHABLE)


@dataclass(frozen=True)
class LocalView:
    """The gateway's own ``ot-daemon`` tables, read in one pass.

    Attributes:
        rloc16: The gateway's RLOC16.
        ext_addr: The gateway's extended address.
        eui64: The gateway's EUI-64, when the radio reports one.
        ml_eid: The gateway's ML-EID.
        mesh_local_prefix: The network's mesh-local prefix, ``<addr>/64``.
        routers: ``router table``.
        children: ``child table``.
        neighbors: ``neighbor table``.
        observed_at: When the tables were read.
    """

    rloc16: int
    ext_addr: str
    eui64: str | None
    ml_eid: str
    mesh_local_prefix: str
    routers: tuple[RouterRow, ...]
    children: tuple[ChildRow, ...]
    neighbors: tuple[NeighborRow, ...]
    observed_at: datetime


@dataclass(frozen=True)
class SweepView:
    """One mesh-wide sweep.

    Attributes:
        routers: ``meshdiag topology ip6-addrs children`` — the routers that answered.
        diagnostics: The answers to one multicast ``networkdiagnostic get``.
        observed_at: When the sweep finished.
        timed_out: ``meshdiag`` ended in ``ResponseTimeout``: some routers did not answer.
    """

    routers: tuple[MeshDiagRouter, ...]
    diagnostics: tuple[DiagResponse, ...]
    observed_at: datetime
    timed_out: bool


@dataclass
class _Node:
    rloc16: int
    role: NodeRole
    ext_addr: str | None = None
    eui64: str | None = None
    ml_eid: str | None = None
    #: When the link to this node's parent was seen, and by what (children only).
    seen_at: datetime | None = None
    seen_by: EdgeSource = "border_router"


@dataclass
class _Identity:
    eui64: str | None = None
    ml_eid: str | None = None


def _is_locator(address: ipaddress.IPv6Address) -> bool:
    """An RLOC or ALOC: interface identifier ``0000:00ff:fe00:xxxx``."""
    return (int(address) & 0xFFFF_FFFF_FFFF_0000) == 0x0000_00FF_FE00_0000


def _shortest_paths(links: dict[int, dict[int, int]], source: int) -> tuple[dict[int, int], dict[int, int]]:
    """Dijkstra over router IDs from ``source``: each reachable router's predecessor and path cost."""
    best = {source: 0}
    predecessor: dict[int, int] = {}
    queue = [(0, source)]
    while queue:
        cost, here = heapq.heappop(queue)
        if cost > best[here]:
            continue
        for there, link in links.get(here, {}).items():
            total = cost + link
            if link < _UNREACHABLE and (there not in best or total < best[there]):
                best[there] = total
                predecessor[there] = here
                heapq.heappush(queue, (total, there))
    return predecessor, best


def _reported_uplink(routes: tuple[EnhancedRoute, ...], gateway_id: int) -> tuple[int, int] | None:
    """The router ID a router forwards gateway-bound traffic to, and that route's cost, from its own TLV 37.

    Returns ``gateway_id`` for a direct link, a router ID for a next hop, or
    ``None`` when the report holds no usable route.
    """
    by_id = {route.router_id: route for route in routes}
    toward = by_id.get(gateway_id)
    if toward is None:
        return None
    direct = _link_cost(toward.lq_in, toward.lq_out) if toward.has_link else _UNREACHABLE
    via = _UNREACHABLE
    if toward.next_hop is not None and toward.next_hop_cost is not None:
        hop = by_id.get(toward.next_hop)
        if hop is not None and hop.has_link:
            via = toward.next_hop_cost + _link_cost(hop.lq_in, hop.lq_out)
    if via < direct and toward.next_hop is not None:
        return toward.next_hop, via
    return (gateway_id, direct) if direct < _UNREACHABLE else None


@dataclass(frozen=True)
class _Uplink:
    """A router's chosen uplink, where it was learned, and the route's cost."""

    rloc16: int
    seen_at: datetime
    source: EdgeSource
    path_cost: int | None


@dataclass(frozen=True)
class _Readings:
    """What was measured over one link, from its lower end's side (see ``Edge``)."""

    lq_out: int | None = None
    lq_in: int | None = None
    #: The gateway's own average RSSI of the link: ``src`` as the gateway hears it.
    rssi_dbm: float | None = None


class _Merge:
    """One ``build_mesh_graph`` call, a step per method."""

    def __init__(self, local: LocalView, sweep: SweepView | None, reports: Iterable[NodeUplinkReport] = ()) -> None:
        self.local = local
        self.sweep = sweep
        self.reports = tuple(reports)
        #: The reports that won, by the reporting node's RLOC16.
        self.reported: dict[int, NodeUplinkReport] = {}
        self.prefix = ipaddress.IPv6Network(local.mesh_local_prefix, strict=False)
        self.gateway_id = router_id_of(local.rloc16) if is_router_rloc16(local.rloc16) else None
        self.own_extra = self._own_extra_addresses()
        self.nodes: dict[int, _Node] = {}
        self.live_router_ids: set[int] = set()
        self.answered: set[int] = set()
        self.router_rloc: dict[int, int] = {}
        self.router_rows = {row.router_id: row for row in local.routers}
        self.child_rows = {row.rloc16: row for row in local.children}
        self.neighbor_rssi = {row.rloc16: row.avg_rssi for row in local.neighbors if row.avg_rssi != _RSSI_INVALID}
        self.swept = {router.router_id: router for router in sweep.routers} if sweep is not None else {}

    # -- addresses ---------------------------------------------------------

    def rloc_address(self, rloc16: int) -> str:
        """``<mesh-local prefix>:0:ff:fe00:<rloc16>`` — every node answers on it."""
        return str(self.prefix[0x0000_00FF_FE00_0000 | rloc16])

    def ml_eid_from(self, addresses: Iterable[str]) -> str | None:
        """The first mesh-local address that is not a locator and not the gateway's own."""
        for text in addresses:
            try:
                address = ipaddress.IPv6Address(text)
            except ValueError:
                continue
            if address in self.prefix and not _is_locator(address) and address not in self.own_extra:
                return str(address)
        return None

    def _own_extra_addresses(self) -> frozenset[ipaddress.IPv6Address]:
        """The gateway's mesh-local addresses other than its ML-EID (its pinned address).

        Another node never carries them, but excluding them keeps them from
        ever being read as one.
        """
        if self.sweep is None:
            return frozenset()
        own: list[str] = []
        for router in self.sweep.routers:
            if router.is_self:
                own.extend(router.ip6_addrs)
        for answer in self.sweep.diagnostics:
            if answer.rloc16 == self.local.rloc16:
                own.extend(answer.ip6_addrs)
        ml_eid = ipaddress.IPv6Address(self.local.ml_eid)
        return frozenset(
            address
            for address in map(ipaddress.IPv6Address, own)
            if address in self.prefix and not _is_locator(address) and address != ml_eid
        )

    def key_of(self, node: _Node) -> str:
        return node.eui64 or node.ml_eid or self.rloc_address(node.rloc16)

    def address_of(self, node: _Node) -> str:
        return node.ml_eid or self.rloc_address(node.rloc16)

    # -- steps -------------------------------------------------------------

    def collect_nodes(self) -> None:
        """Routers from the gateway's router table; children from its child table and the sweep."""
        local = self.local
        self.nodes[local.rloc16] = _Node(local.rloc16, "border_router", local.ext_addr, local.eui64, local.ml_eid)
        for row in local.routers:
            if row.rloc16 != local.rloc16:
                self.live_router_ids.add(row.router_id)
                self.nodes[row.rloc16] = _Node(row.rloc16, "router", row.ext_addr)
        for child in local.children:
            self.nodes[child.rloc16] = _Node(child.rloc16, "leaf", child.ext_addr, seen_at=local.observed_at)
        self.router_rloc = {router_id_of(rloc): rloc for rloc, node in self.nodes.items() if node.role != "leaf"}
        if self.sweep is None:
            return
        by_ext, ext_by_rloc = self._sweep_identities()
        for router in self.sweep.routers:
            self.answered.add(router.router_id)
            if router.rloc16 == local.rloc16 or router.router_id not in self.live_router_ids:
                continue
            for child in router.children:
                # A sweep taken while the gateway was briefly a child (as it
                # is while re-attaching) lists it under its parent. It is the
                # border router, already in the graph: a second copy would
                # share its key and hide it.
                if child.is_self or ext_by_rloc.get(child.rloc16) == local.ext_addr:
                    continue
                if child.rloc16 not in self.nodes:
                    self.nodes[child.rloc16] = _Node(
                        child.rloc16,
                        "leaf",
                        ext_by_rloc.get(child.rloc16),
                        seen_at=self.sweep.observed_at,
                        seen_by="sweep",
                    )
        for node in self.nodes.values():
            identity = by_ext.get(node.ext_addr or "")
            if node.role != "border_router" and identity is not None:
                node.eui64, node.ml_eid = identity.eui64, identity.ml_eid

    def _sweep_identities(self) -> tuple[dict[str, _Identity], dict[int, str]]:
        """EUI-64 and ML-EID by extended address, and extended address by RLOC16."""
        assert self.sweep is not None
        by_ext: dict[str, _Identity] = {}
        ext_by_rloc: dict[int, str] = {}
        for router in self.sweep.routers:
            ext_by_rloc[router.rloc16] = router.ext_addr
            by_ext.setdefault(router.ext_addr, _Identity()).ml_eid = self.ml_eid_from(router.ip6_addrs)
        for answer in self.sweep.diagnostics:
            if answer.ext_addr is None:
                continue
            if answer.rloc16 is not None:
                ext_by_rloc[answer.rloc16] = answer.ext_addr
            identity = by_ext.setdefault(answer.ext_addr, _Identity())
            identity.eui64 = answer.eui64 or identity.eui64
            identity.ml_eid = self.ml_eid_from(answer.ip6_addrs) or identity.ml_eid
        return by_ext, ext_by_rloc

    def _router_links(self) -> dict[int, dict[int, int]]:
        """Link costs between router IDs: the gateway's own links, plus every link meshdiag heard."""
        links: dict[int, dict[int, int]] = {}

        def add(a: int, b: int, cost: int) -> None:
            for x, y in ((a, b), (b, a)):
                row = links.setdefault(x, {})
                row[y] = min(cost, row.get(y, _UNREACHABLE))

        if self.gateway_id is not None:
            for row in self.local.routers:
                if row.link and row.router_id != self.gateway_id:
                    add(self.gateway_id, row.router_id, _link_cost(row.lq_in, row.lq_out))
        if self.sweep is not None:
            for router in self.sweep.routers:
                for other, quality in router.links.items():
                    add(router.router_id, other, _LINK_COST.get(quality, _UNREACHABLE))
        return links

    def router_uplinks(self) -> dict[int, _Uplink]:
        """Each router's uplink, keyed by the router's RLOC16 (see the module docstring)."""
        if self.gateway_id is None:
            return {}
        gateway_id = self.gateway_id
        predecessors, costs = _shortest_paths(self._router_links(), gateway_id)
        diagnostics = self.sweep.diagnostics if self.sweep is not None else ()
        reports = {
            router_id_of(answer.rloc16): answer.enhanced_route
            for answer in diagnostics
            if answer.rloc16 is not None and is_router_rloc16(answer.rloc16) and answer.enhanced_route
        }
        heard_by_sweep = {rid for r in self.sweep.routers for rid in (r.router_id, *r.links)} if self.sweep else set()
        sweep_at = self.sweep.observed_at if self.sweep is not None else self.local.observed_at
        local_at = self.local.observed_at

        uplinks: dict[int, _Uplink] = {}
        source: EdgeSource
        for router_id in self.live_router_ids:
            reported = _reported_uplink(reports[router_id], gateway_id) if router_id in reports else None
            if reported is not None:
                choice, cost, seen_at, source = reported[0], reported[1], sweep_at, "sweep"
            elif router_id in predecessors:
                choice, cost = predecessors[router_id], costs[router_id]
                seen_at, source = (sweep_at, "sweep") if router_id in heard_by_sweep else (local_at, "border_router")
            else:
                row = self.router_rows.get(router_id)
                if row is None or row.next_hop is None:
                    continue
                choice, cost, seen_at, source = row.next_hop, row.path_cost, local_at, "border_router"
            rloc = self.router_rloc.get(router_id)
            if rloc is not None and choice in self.router_rloc:
                uplinks[rloc] = _Uplink(self.router_rloc[choice], seen_at, source, cost)
        return uplinks

    def apply_reports(self, uplinks: dict[int, _Uplink]) -> None:
        """Let each node's own report name it and, when fresh enough, its uplink (see the module docstring)."""
        for report in self.reports:
            if report.role not in ATTACHED_ROLES:
                continue
            node = self.nodes.get(report.rloc16)
            if node is None:
                node = self._reported_child(report)
                if node is None:
                    continue
            if node.role == "border_router" or node.ext_addr not in (None, report.ext_addr):
                continue
            if node.eui64 not in (None, report.eui64):
                continue
            node.ext_addr, node.eui64 = report.ext_addr, report.eui64
            if self._reported_uplink_is_known(report):
                self._take_uplink(node, report, uplinks)

    def _reported_child(self, report: NodeUplinkReport) -> _Node | None:
        """A child only the report names, under a router the gateway's router table lists; else ``None``."""
        if report.role != "child" or is_router_rloc16(report.rloc16):
            return None
        if router_id_of(report.rloc16) not in self.router_rloc:
            return None
        node = _Node(report.rloc16, "leaf", seen_at=report.observed_at, seen_by="node_reported")
        self.nodes[report.rloc16] = node
        return node

    def _reported_uplink_is_known(self, report: NodeUplinkReport) -> bool:
        """The report's uplink is a node the graph holds, under the extended address the report names."""
        if report.up_rloc16 is None:
            return False
        dst = self.nodes.get(report.up_rloc16)
        if dst is None or dst.rloc16 == report.rloc16:
            return False
        return report.up_ext_addr is None or dst.ext_addr in (None, report.up_ext_addr)

    def _report_wins(self, report: NodeUplinkReport, seen_at: datetime) -> bool:
        """Whether a report replaces an uplink learned at ``seen_at``: it is current, or not older."""
        return self.local.observed_at - report.observed_at <= REPORT_CURRENT_FOR or report.observed_at >= seen_at

    def _take_uplink(self, node: _Node, report: NodeUplinkReport, uplinks: dict[int, _Uplink]) -> None:
        assert report.up_rloc16 is not None
        if node.role == "leaf":
            # A child's parent is the router its RLOC16 names; a report
            # naming another contradicts its own address.
            if self.router_rloc.get(router_id_of(node.rloc16)) != report.up_rloc16:
                return
            if node.seen_at is not None and not self._report_wins(report, node.seen_at):
                return
            node.seen_at, node.seen_by = report.observed_at, "node_reported"
        elif node.role == "router":
            if self.nodes[report.up_rloc16].role == "leaf":
                return
            current = uplinks.get(node.rloc16)
            if current is not None and not self._report_wins(report, current.seen_at):
                return
            cost = report.path_cost if report.path_cost is not None else (current.path_cost if current else None)
            uplinks[node.rloc16] = _Uplink(report.up_rloc16, report.observed_at, "node_reported", cost)
        else:
            return
        self.reported[node.rloc16] = report

    def readings(self, src: _Node, dst_rloc: int) -> _Readings:
        """What was measured over ``src``'s link to ``dst_rloc``.

        A link to the gateway is read from the gateway's own tables — its
        router or child table for link quality (their *LQ In* is what the
        gateway hears, the link's outbound side from ``src``), its neighbour
        table for RSSI. Any other link is read from what the sweep heard at
        each end.
        """
        if dst_rloc == self.local.rloc16:
            rssi = self.neighbor_rssi.get(src.rloc16)
            if src.role == "leaf":
                child = self.child_rows.get(src.rloc16)
                return _Readings(lq_out=child.lq_in if child is not None else None, rssi_dbm=rssi)
            row = self.router_rows.get(router_id_of(src.rloc16))
            if row is None or not row.link:
                return _Readings(rssi_dbm=rssi)
            return _Readings(lq_out=row.lq_in, lq_in=row.lq_out, rssi_dbm=rssi)
        at_dst = self.swept.get(router_id_of(dst_rloc))
        if src.role == "leaf":
            # meshdiag prints lq:0 for a child whose link it has not measured.
            lq = next((c.lq for c in at_dst.children if c.rloc16 == src.rloc16), 0) if at_dst is not None else 0
            return _Readings(lq_out=lq or None)
        at_src = self.swept.get(router_id_of(src.rloc16))
        return _Readings(
            lq_out=at_dst.links.get(router_id_of(src.rloc16)) if at_dst is not None else None,
            lq_in=at_src.links.get(router_id_of(dst_rloc)) if at_src is not None else None,
        )

    def _uplink_edge(self, node: _Node, uplinks: dict[int, _Uplink]) -> tuple[Edge, _Node] | None:
        """``node``'s uplink as an edge, and the node it leads to; ``None`` when it has none.

        A child's route costs its parent's route plus its own link to it.
        """
        kind: EdgeKind
        source: EdgeSource
        cost: int | None
        if node.role == "router" and node.rloc16 in uplinks:
            uplink = uplinks[node.rloc16]
            dst_rloc, seen_at, source, cost = uplink.rloc16, uplink.seen_at, uplink.source, uplink.path_cost
            kind = "route"
        elif node.role == "leaf" and router_id_of(node.rloc16) in self.router_rloc:
            assert node.seen_at is not None
            dst_rloc, seen_at, kind = self.router_rloc[router_id_of(node.rloc16)], node.seen_at, "parent"
            source = node.seen_by
            cost = None
        else:
            return None
        readings = self.readings(node, dst_rloc)
        if kind == "parent" and readings.lq_out is not None:
            parent = uplinks.get(dst_rloc)
            parent_cost = 0 if dst_rloc == self.local.rloc16 else (parent.path_cost if parent is not None else None)
            if parent_cost is not None:
                cost = parent_cost + _LINK_COST[readings.lq_out]
        dst = self.nodes[dst_rloc]
        rssi, margin = readings.rssi_dbm, None
        report = self.reported.get(node.rloc16)
        if report is not None:
            rssi = report.rssi_dbm if report.rssi_dbm is not None else rssi
            margin = report.link_margin_db
            cost = report.path_cost if report.path_cost is not None else cost
        edge = Edge(
            src=self.key_of(node),
            dst=self.key_of(dst),
            kind=kind,
            observed_at=seen_at,
            source=source,
            lq_out=readings.lq_out,
            lq_in=readings.lq_in,
            link_margin_db=margin,
            rssi_dbm=rssi,
            # The gateway's neighbour table is the gateway hearing src; the
            # node's report is src hearing its uplink.
            rssi_out_dbm=readings.rssi_dbm,
            rssi_in_dbm=report.rssi_dbm if report is not None else None,
            path_cost=cost,
        )
        return edge, dst

    def neighbor_edges(self, uplinks: dict[int, _Uplink]) -> list[Edge]:
        """Router-to-router links that no router routes over: the mesh's spare paths.

        The gateway's own links come from its router table; the rest from the
        sweep. Each pair once, lower router ID first.
        """
        used = {frozenset((rloc, uplink.rloc16)) for rloc, uplink in uplinks.items()}
        pairs: dict[frozenset[int], tuple[EdgeSource, datetime]] = {}
        if self.gateway_id is not None:
            own = ("border_router", self.local.observed_at)
            for row in self.local.routers:
                if row.link and row.router_id in self.live_router_ids:
                    pairs.setdefault(frozenset((self.gateway_id, row.router_id)), own)
        if self.sweep is not None:
            for router in self.sweep.routers:
                for other in router.links:
                    pairs.setdefault(frozenset((router.router_id, other)), ("sweep", self.sweep.observed_at))
        edges = []
        for pair, (source, seen_at) in sorted(pairs.items(), key=lambda item: sorted(item[0])):
            low, high = sorted(pair)
            if low not in self.router_rloc or high not in self.router_rloc:
                continue
            src_rloc, dst_rloc = self.router_rloc[low], self.router_rloc[high]
            if frozenset((src_rloc, dst_rloc)) in used:
                continue
            if dst_rloc != self.local.rloc16 and src_rloc == self.local.rloc16:
                src_rloc, dst_rloc = dst_rloc, src_rloc
            src = self.nodes[src_rloc]
            readings = self.readings(src, dst_rloc)
            edges.append(
                Edge(
                    src=self.key_of(src),
                    dst=self.key_of(self.nodes[dst_rloc]),
                    kind="neighbor",
                    observed_at=seen_at,
                    source=source,
                    lq_out=readings.lq_out,
                    lq_in=readings.lq_in,
                    rssi_dbm=readings.rssi_dbm,
                    rssi_out_dbm=readings.rssi_dbm,
                )
            )
        return edges

    def emit(self, uplinks: dict[int, _Uplink]) -> MeshGraph:
        edges = [found[0] for node in self.nodes.values() if (found := self._uplink_edge(node, uplinks)) is not None]
        edges.extend(self.neighbor_edges(uplinks))
        return self._graph(edges)

    def _graph(self, edges: list[Edge]) -> MeshGraph:
        records = tuple(
            NodeRecord(
                key=self.key_of(node),
                role=node.role,
                addresses=tuple(dict.fromkeys((self.address_of(node), self.rloc_address(node.rloc16)))),
                eui64=node.eui64,
                native_id=f"0x{node.rloc16:04x}",
            )
            for node in self.nodes.values()
        )
        unreachable: tuple[str, ...] = ()
        complete = False
        if self.sweep is not None:
            missing = sorted(rid for rid in self.live_router_ids if rid not in self.answered)
            unreachable = tuple(self.key_of(self.nodes[self.router_rloc[rid]]) for rid in missing)
            complete = not self.sweep.timed_out and not missing and self.gateway_id is not None
        return MeshGraph(
            nodes=records,
            edges=tuple(edges),
            as_of=self.local.observed_at,
            complete=complete,
            border_router_key=self.key_of(self.nodes[self.local.rloc16]),
            unreachable=unreachable,
        )


def build_mesh_graph(
    local: LocalView,
    sweep: SweepView | None,
    reports: Iterable[NodeUplinkReport] = (),
) -> MeshGraph:
    """Merge the gateway's tables, the last sweep (if any) and the nodes' own reports into the generic graph."""
    merge = _Merge(local, sweep, reports)
    merge.collect_nodes()
    uplinks = merge.router_uplinks()
    merge.apply_reports(uplinks)
    return merge.emit(uplinks)
