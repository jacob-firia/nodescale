# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""One contract suite, run against every border-router adapter.

Each adapter is exercised through the contract only: the wsbrd adapter with its
real D-Bus clients and wsbrd's bus interface faked underneath them (so the RoutingGraph
decode is the production one), the OpenThread adapter with its real control
client and parsers over a fake ot-daemon (``ot_fake``), the mock adapter over a
fixed registry. A future adapter joins by adding one entry to ``ADAPTERS``; if
it cannot pass these, it does not implement the contract.

An adapter built for an empty fleet (``count == 0``) is one whose border router
has nothing to report. For OpenThread that is a daemon that is not answering:
the gateway itself is always a node of its own Thread mesh, so the only read
that comes back empty is one that reached nothing.
"""

from __future__ import annotations

import ipaddress
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, patch

import pytest

from src.core.gateway.ports import RCPLogSourcePort, RCPManagerPort
from src.mesh.border_router.contract import (
    BORDER_ROUTER_KINDS,
    BorderRouterAdapter,
    Capabilities,
    MeshGraph,
    parent_view,
)
from src.mesh.border_router.mock import MockBorderRouterAdapter
from src.mesh.border_router.openthread import OpenThreadBorderRouterAdapter
from src.mesh.border_router.ot_ctl import OtCtlClient
from src.mesh.border_router.wsbrd import WsbrdBorderRouterAdapter
from src.mesh.border_router.wsbrd_dbus import WsbrdBus
from src.mesh.coap_rpc import THREAD_TIMING, WISUN_TIMING, MeshTiming

from .ot_fake import FakeDaemonSession, FakeOtMesh, unreachable

if TYPE_CHECKING:
    from collections.abc import Callable

pytestmark = pytest.mark.unit

FLEET_SIZE = 20
WSBRD_BR = "fd12:3456::1"


class _FakeWsbrdBus:
    """The com.silabs.Wisun.BorderRouter interface, as dbus-fast would proxy it."""

    def __init__(self, routing_graph: list[Any]) -> None:
        self._routing_graph = routing_graph
        self.call_ie_custom_insert = AsyncMock()
        self.call_increment_rpl_dodag_version_number = AsyncMock()

    async def get_routing_graph(self) -> list[Any]:
        return self._routing_graph

    async def get_rcp_api_version(self) -> tuple[int, int, int]:
        return (2, 13, 1)

    async def get_tx_duration(self) -> int:
        return 1234


def _wsbrd_graph(count: int) -> list[Any]:
    """A wsbrd RoutingGraph, a(aybaay): the border router, then a tree of nodes."""

    def raw(addr: str) -> bytes:
        return ipaddress.IPv6Address(addr).packed

    if count == 0:
        return []
    nodes = [f"fd12:3456::{i + 0x10:x}" for i in range(count)]
    graph: list[Any] = [[raw(WSBRD_BR), False, []]]
    for index, node in enumerate(nodes):
        parent = WSBRD_BR if index < 3 else nodes[(index - 3) // 3]
        graph.append([raw(node), index >= count - 5, [raw(parent)]])
    return graph


def _wsbrd(count: int) -> BorderRouterAdapter:
    bus = _FakeWsbrdBus(_wsbrd_graph(count))
    patch.object(WsbrdBus, "interface", AsyncMock(return_value=bus)).start()
    return WsbrdBorderRouterAdapter()


def _mock(count: int) -> BorderRouterAdapter:
    ids = [f"wp_{i:03d}" for i in range(count)]
    return MockBorderRouterAdapter(registered_node_ids=lambda: ids)


def _mock_thread(count: int) -> BorderRouterAdapter:
    ids = [f"wp_{i:03d}" for i in range(count)]
    return MockBorderRouterAdapter(registered_node_ids=lambda: ids, technology="thread", thread_faults=False)


def _openthread(count: int) -> BorderRouterAdapter:
    mesh = FakeOtMesh(count)
    connect = (lambda: FakeDaemonSession(mesh)) if count else unreachable
    return OpenThreadBorderRouterAdapter(ctl=OtCtlClient("fake", connect=connect))


ADAPTERS: dict[str, Callable[[int], BorderRouterAdapter]] = {
    "wsbrd": _wsbrd,
    "openthread": _openthread,
    "mock": _mock,
    "mock-thread": _mock_thread,
}


@pytest.fixture(params=sorted(ADAPTERS))
def make_adapter(request: pytest.FixtureRequest) -> Any:
    yield ADAPTERS[request.param]
    patch.stopall()


class TestIdentity:
    def test_kind_is_a_selector_value(self, make_adapter: Any) -> None:
        assert make_adapter(FLEET_SIZE).kind in BORDER_ROUTER_KINDS

    def test_capabilities_are_declared(self, make_adapter: Any) -> None:
        assert isinstance(make_adapter(FLEET_SIZE).capabilities, Capabilities)

    def test_refresh_verbs_are_advertised_exactly_when_offered(self, make_adapter: Any) -> None:
        adapter = make_adapter(FLEET_SIZE)
        assert bool(adapter.capabilities.refresh_operations) == (adapter.network_refresh is not None)


class TestDeclaredFacts:
    """What generic mesh code asks the adapter, instead of branching on the stack's name."""

    def test_timing_is_declared(self, make_adapter: Any) -> None:
        assert isinstance(make_adapter(FLEET_SIZE).capabilities.timing, MeshTiming)

    async def test_a_declared_tx_counter_reads_a_count_or_nothing(self, make_adapter: Any) -> None:
        counter = make_adapter(FLEET_SIZE).tx_counter
        if counter is None:
            pytest.skip("no transmit counter declared")
        value = await counter()
        assert value is None or isinstance(value, int)


#: Each adapter's own declaration: its CoAP timing, whether it reads a transmit
#: counter (and so runs a TX-wedge detector), and whether its node ids are EUI-64s.
DECLARED: dict[str, tuple[MeshTiming, bool, bool]] = {
    "wsbrd": (WISUN_TIMING, True, True),
    "openthread": (THREAD_TIMING, False, True),
    "mock": (WISUN_TIMING, True, False),
    "mock-thread": (THREAD_TIMING, False, False),
}


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_each_adapter_declares_its_timing_tx_counter_and_ids(name: str) -> None:
    try:
        adapter = ADAPTERS[name](FLEET_SIZE)
        timing, has_tx_counter, ids_are_eui64 = DECLARED[name]
        assert adapter.capabilities.timing is timing
        assert (adapter.tx_counter is not None) is has_tx_counter
        assert adapter.capabilities.ids_are_eui64 is ids_are_eui64
    finally:
        patch.stopall()


async def test_the_wsbrd_tx_counter_reads_txduration() -> None:
    try:
        counter = _wsbrd(FLEET_SIZE).tx_counter
        assert counter is not None
        assert await counter() == 1234
    finally:
        patch.stopall()


class TestTopology:
    @pytest.mark.parametrize("mode", ["cached", "passive", "active"])
    async def test_every_mode_returns_a_graph(self, make_adapter: Any, mode: Any) -> None:
        graph = await make_adapter(FLEET_SIZE).get_topology(mode)
        assert isinstance(graph, MeshGraph)

    async def test_the_graph_holds_the_fleet_and_one_border_router(self, make_adapter: Any) -> None:
        graph = await make_adapter(FLEET_SIZE).get_topology()
        roles = [n.role for n in graph.nodes]
        assert roles.count("border_router") == 1
        assert len(graph.nodes) == FLEET_SIZE + 1
        assert graph.border_router_key is not None
        assert graph.complete is True

    async def test_every_edge_endpoint_is_a_node(self, make_adapter: Any) -> None:
        graph = await make_adapter(FLEET_SIZE).get_topology()
        keys = {n.key for n in graph.nodes}
        assert graph.edges
        assert all(e.src in keys and e.dst in keys for e in graph.edges)

    async def test_edges_are_stamped_no_later_than_the_graph(self, make_adapter: Any) -> None:
        graph = await make_adapter(FLEET_SIZE).get_topology()
        assert all(e.observed_at <= graph.as_of for e in graph.edges)

    async def test_a_parent_hierarchy_gives_every_node_one_preferred_uplink(self, make_adapter: Any) -> None:
        adapter = make_adapter(FLEET_SIZE)
        if not adapter.capabilities.has_parent_hierarchy:
            pytest.skip("no parent hierarchy to check")
        graph = await adapter.get_topology()
        for node in graph.nodes:
            preferred = [e for e in graph.edges if e.src == node.key and e.kind == "parent" and e.preference == 0]
            assert len(preferred) == (0 if node.role == "border_router" else 1), node.key

    async def test_the_graph_agrees_with_the_parent_pointer_view(self, make_adapter: Any) -> None:
        """Both views come from one read of the border router; they must not
        disagree about any node's preferred uplink.

        A graph may key nodes by something other than an address (an EUI-64),
        so an entry's address is resolved to its node through the addresses
        the node lists; an uplink is a preferred ``parent`` edge or, in a
        router mesh, a ``route`` edge.
        """
        adapter = make_adapter(FLEET_SIZE)
        entries = await adapter.topology_client.get_routing_graph()
        graph = await adapter.get_topology()

        def canonical(text: str) -> str:
            return str(ipaddress.IPv6Address(text)) if ":" in text else text

        key_of = {canonical(a): n.key for n in graph.nodes for a in n.addresses}

        def node(address: str) -> str:
            return key_of.get(canonical(address), canonical(address))

        uplink = {e.src: e.dst for e in graph.edges if e.kind in ("parent", "route") and e.preference == 0}
        for entry in entries:
            if entry.parent_ipv6_addrs:
                assert uplink[node(entry.node_ipv6)] == node(entry.parent_ipv6_addrs[0])

    async def test_the_parent_pointer_view_is_derived_from_the_graph(self, make_adapter: Any) -> None:
        """Rollout depth and the map's legacy links read one derivation on every stack."""
        adapter = make_adapter(FLEET_SIZE)
        assert await adapter.topology_client.get_routing_graph() == parent_view(await adapter.get_topology("cached"))

    async def test_an_empty_mesh_is_not_complete(self, make_adapter: Any) -> None:
        adapter = make_adapter(0)
        graph = await adapter.get_topology()
        assert graph.nodes == ()
        assert graph.complete is False


class TestRadioControl:
    def test_rcp_manager_satisfies_its_port(self, make_adapter: Any) -> None:
        manager = make_adapter(FLEET_SIZE).create_rcp_manager(force_container=True)
        assert isinstance(manager, RCPManagerPort)

    def test_rcp_log_source_satisfies_its_port(self, make_adapter: Any) -> None:
        source = make_adapter(FLEET_SIZE).create_rcp_log_source(since_unix_s=None)
        assert isinstance(source, RCPLogSourcePort)


class TestNetworkRefresh:
    async def test_each_advertised_verb_succeeds(self, make_adapter: Any) -> None:
        adapter = make_adapter(FLEET_SIZE)
        verbs = {
            "pan_version_increment": "increment_pan_version",
            "rpl_dodag_version_increment": "increment_rpl_dodag_version",
        }
        for operation in adapter.capabilities.refresh_operations:
            result = await getattr(adapter.network_refresh, verbs[operation])()
            assert result["status"] == "success", operation


class TestLifecycle:
    async def test_close_is_safe_twice(self, make_adapter: Any) -> None:
        adapter = make_adapter(FLEET_SIZE)
        await adapter.close()
        await adapter.close()
