# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A Thread-shaped mock mesh over the registered fleet — the map's laptop fixture.

The Wi-SUN mock is a tree of parents with no link readings, because wsbrd's
routing graph carries none. A Thread partition looks different on a map, and
the difference is what the map has to get right:

* **Routers and children.** Every fourth node (in sorted id order, which is
  field order in the generated scenarios) is a router, at most 32 — Thread's
  cap — and the three nodes after it are its children. Three routers reach the
  gateway directly; the rest route through the router tier above.
* **Link readings of every kind.** Each uplink carries link quality 1, 2 or 3
  (from a digest of the node's id, so it never changes). The first tier also
  carries the RSSI the gateway's neighbour table would give; every third
  deeper router a node-reported link margin and RSSI, which is what a node
  reporting its own uplink will send; the rest link quality alone, as a sweep
  gives it. So the map's colour falls back through margin, RSSI and link
  quality on one screen.
* **Spare paths.** Each router's link to the router before it, when neither
  routes over it, is a ``neighbor`` edge.
* **What a real sweep leaves behind** (``faults``, on by default): one router's
  uplink was last seen twenty minutes ago, and one router did not answer — it
  is still drawn from the gateway's router table, with no readings, and its
  children are unknown, so the graph is not complete.
"""

from __future__ import annotations

import hashlib
import itertools
from datetime import timedelta
from typing import TYPE_CHECKING

from src.mesh.border_router.contract import Edge, EdgeSource, MeshGraph, NodeRecord

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import datetime

#: One node in this many is a router; the rest are its children.
MOCK_THREAD_ROUTER_EVERY = 4
#: Thread's cap on routers in a partition.
MOCK_THREAD_MAX_ROUTERS = 32
#: Routers with a direct link to the gateway.
MOCK_THREAD_FIRST_TIER = 3
#: How long ago the mock's sweep ran.
MOCK_THREAD_SWEEP_AGE = timedelta(seconds=60)
#: How long ago the stale uplink was last seen — older than any sweep interval.
MOCK_THREAD_STALE_AGE = timedelta(minutes=20)

#: Route cost per link quality, as Thread counts it.
_COST = {3: 1, 2: 2, 1: 4}
#: The link-quality pattern, indexed by a node's digest.
_QUALITY = (3, 3, 2, 1)
#: Link margin at the bottom of each quality band (Thread: LQ 3 above 20 dB, 2 above 10, 1 above 2).
_MARGIN_FLOOR = {3: 24, 2: 14, 1: 6}
#: A 2.4 GHz noise floor, to turn a margin into an RSSI.
_NOISE_FLOOR_DBM = -100


def _rank(device_id: str) -> int:
    """A number that belongs to this node forever (not ``hash()``, which is salted per process)."""
    return int.from_bytes(hashlib.blake2b(device_id.encode(), digest_size=8).digest(), "big")


def _quality(device_id: str) -> int:
    return _QUALITY[_rank(device_id) % len(_QUALITY)]


def thread_shaped_graph(
    device_ids: Iterable[str],
    *,
    as_of: datetime,
    faults: bool = True,
    border_router_key: str = "mock-border-router",
) -> MeshGraph:
    """The Thread partition drawn over ``device_ids`` (see the module docstring).

    Args:
        device_ids: The registered fleet; keys and addresses are the ids
            themselves, as in the Wi-SUN mock, so the map joins on them.
        as_of: When the graph is read.
        faults: Add the stale uplink and the router that did not answer.
            Needs at least four routers; a smaller fleet is always healthy.
        border_router_key: The gateway's key in the graph.
    """
    ordered = sorted(device_ids)
    if not ordered:
        return MeshGraph(nodes=(), edges=(), as_of=as_of, complete=False, border_router_key=None)
    br = border_router_key
    sweep_at = as_of - MOCK_THREAD_SWEEP_AGE
    routers = ordered[::MOCK_THREAD_ROUTER_EVERY][:MOCK_THREAD_MAX_ROUTERS]
    router_set = set(routers)
    faulty = faults and len(routers) >= MOCK_THREAD_FIRST_TIER + 1
    silent = routers[len(routers) // 2] if faulty else None
    stale = routers[-1] if faulty else None

    nodes = [NodeRecord(key=br, role="border_router")]
    edges: list[Edge] = []
    uplink_of: dict[str, str] = {}
    cost_of = {br: 0}

    for index, router in enumerate(routers):
        up = br if index < MOCK_THREAD_FIRST_TIER else routers[(index - MOCK_THREAD_FIRST_TIER) // 2]
        uplink_of[router] = up
        quality = _quality(router)
        cost_of[router] = cost_of[up] + _COST[quality]
        nodes.append(NodeRecord(key=router, role="router", addresses=(router,), native_id=f"0x{index << 10:04x}"))
        margin = _MARGIN_FLOOR[quality] + _rank(router) % 5
        source: EdgeSource
        if router == silent:
            edges.append(Edge(src=router, dst=up, kind="route", observed_at=as_of, source="border_router"))
            continue
        observed, source = sweep_at, "sweep"
        margin_db: float | None = None
        rssi_dbm: float | None = None
        rssi_out: float | None = None
        rssi_in: float | None = None
        if up == br:
            observed, source, rssi_dbm = as_of, "border_router", float(margin + _NOISE_FLOOR_DBM)
            # The gateway hears the router; the router, polled, reports how it
            # hears the gateway, a few dB apart as real links are.
            rssi_out, rssi_in = rssi_dbm, rssi_dbm - _rank(router) % 4
        elif index % 3 == 0:
            observed, source = as_of, "node_reported"
            margin_db, rssi_dbm = float(margin), float(margin + _NOISE_FLOOR_DBM)
            rssi_in = rssi_dbm
        if router == stale:
            observed, source = as_of - MOCK_THREAD_STALE_AGE, "sweep"
        edges.append(
            Edge(
                src=router,
                dst=up,
                kind="route",
                observed_at=observed,
                source=source,
                lq_out=quality,
                lq_in=quality,
                link_margin_db=margin_db,
                rssi_dbm=rssi_dbm,
                rssi_out_dbm=rssi_out,
                rssi_in_dbm=rssi_in,
                path_cost=cost_of[router],
            )
        )

    for position, node in enumerate(ordered):
        if node in router_set:
            continue
        parent = routers[(position // MOCK_THREAD_ROUTER_EVERY) % len(routers)]
        if parent == silent:
            continue
        quality = _quality(node)
        nodes.append(NodeRecord(key=node, role="leaf", addresses=(node,)))
        edges.append(
            Edge(
                src=node,
                dst=parent,
                kind="parent",
                observed_at=sweep_at,
                source="sweep",
                lq_out=quality,
                path_cost=cost_of[parent] + _COST[quality],
            )
        )

    for lower, upper in itertools.pairwise(routers):
        if uplink_of[upper] == lower or uplink_of[lower] == upper:
            continue
        quality = min(_quality(lower), _quality(upper))
        edges.append(
            Edge(
                src=upper,
                dst=lower,
                kind="neighbor",
                observed_at=sweep_at,
                source="sweep",
                lq_out=quality,
                lq_in=quality,
            )
        )

    return MeshGraph(
        nodes=tuple(nodes),
        edges=tuple(edges),
        as_of=as_of,
        complete=silent is None,
        border_router_key=br,
        unreachable=(silent,) if silent is not None else (),
    )
