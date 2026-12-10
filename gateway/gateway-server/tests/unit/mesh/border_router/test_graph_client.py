# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The parent-view client: the graph's parent pointers, and the adapter's close.

What a border router keeps beside its graph (a transmit counter, routed nodes,
the running network name) is not topology: the adapter offers it through its
own optional readers, so the client every adapter serves reads only the graph.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.mesh.border_router.contract import Edge, MeshGraph, NodeRecord, TopologyEntry
from src.mesh.border_router.graph_client import GraphTopologyClient
from src.mesh.topology_client import TopologyClient

pytestmark = pytest.mark.unit

AS_OF = datetime(2026, 1, 1, tzinfo=UTC)


async def _graph(mode):
    return MeshGraph(
        nodes=(
            NodeRecord(key="fd00::1", role="border_router", addresses=("fd00::1",)),
            NodeRecord(key="fd00::2", role="leaf", addresses=("fd00::2",)),
        ),
        edges=(Edge(src="fd00::2", dst="fd00::1", kind="parent", observed_at=AS_OF),),
        as_of=AS_OF,
        complete=True,
        border_router_key="fd00::1",
    )


async def test_the_routing_graph_is_the_graphs_parent_view() -> None:
    assert await GraphTopologyClient(_graph).get_routing_graph() == [
        TopologyEntry(node_ipv6="fd00::1", is_leaf=False, parent_ipv6_addrs=[]),
        TopologyEntry(node_ipv6="fd00::2", is_leaf=True, parent_ipv6_addrs=["fd00::1"]),
    ]


async def test_close_releases_what_the_adapter_hands_it() -> None:
    closed: list[bool] = []

    async def on_close() -> None:
        closed.append(True)

    client = GraphTopologyClient(_graph, on_close=on_close)
    await client.close()
    assert closed == [True]


def test_the_topology_client_reads_only_the_graph() -> None:
    """A border router's other readings belong to the adapter, not to every topology client."""
    members = {name for name in vars(TopologyClient) if not name.startswith("_")}
    assert members == {"get_routing_graph", "close"}
