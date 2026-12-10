# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""MockTopologyClient builds a mesh, not a star.

A star would make three surfaces vacuous at once: the weak-links overlay would
have no links to weigh, the problem list could never say "these devices
are all behind that one", and the depth-ordered firmware rollout had nothing to
order, because every node would be a direct child of the border router. Each of
those would render fine and say nothing.

Two properties matter more than the exact shape: the graph is **stable** (a node
does not change its own identity between polls) and it is **deep** (some nodes
route through others). Empty parents fail the second; an ``is_leaf`` drawn fresh on
every call fails the first, flickering a node between Limited-Function and
full-function while nothing about it changes.
"""

import asyncio
import ipaddress
from typing import Any

import pytest

from src.mesh.border_router.contract import RoutedNode, TopologyEntry
from src.mesh.border_router.wsbrd_dbus import DBusTopologyClient, WisunRunningValues, WsbrdBus
from src.mesh.topology_client import MOCK_BRANCHING, MOCK_ROOT_COUNT, MockTopologyClient

pytestmark = pytest.mark.unit


def _ids(count: int) -> list[str]:
    return [f"wp_{i:03d}" for i in range(count)]


@pytest.fixture
def node_ipv6s() -> Any:
    return ["fd00::1", "fd00::2", "fd00::3"]


@pytest.fixture
def client(node_ipv6s: Any) -> Any:
    return MockTopologyClient(get_node_ipv6s=lambda: node_ipv6s)


class TestGraphMembership:
    """Whatever the shape, the graph is exactly the registry."""

    @pytest.mark.asyncio
    async def test_one_entry_per_node(self, client: Any, node_ipv6s: Any) -> None:
        entries = await client.get_routing_graph()
        assert len(entries) == len(node_ipv6s)

    @pytest.mark.asyncio
    async def test_contains_exactly_the_registered_nodes(self, client: Any, node_ipv6s: Any) -> None:
        entries = await client.get_routing_graph()
        assert {e.node_ipv6 for e in entries} == set(node_ipv6s)

    @pytest.mark.asyncio
    async def test_empty_registry_returns_empty_topology(self) -> None:
        client = MockTopologyClient(get_node_ipv6s=list)
        assert await client.get_routing_graph() == []

    @pytest.mark.asyncio
    async def test_topology_follows_the_registry(self) -> None:
        nodes = ["fd00::1", "fd00::2", "fd00::3"]
        client = MockTopologyClient(get_node_ipv6s=lambda: nodes)
        assert len(await client.get_routing_graph()) == 3

        nodes.clear()
        nodes.append("fd00::1")

        entries = await client.get_routing_graph()
        assert len(entries) == 1
        assert entries[0].node_ipv6 == "fd00::1"

    @pytest.mark.asyncio
    async def test_entries_are_topology_entry_instances(self, client: Any) -> None:
        entries = await client.get_routing_graph()
        assert all(isinstance(e, TopologyEntry) for e in entries)

    @pytest.mark.asyncio
    async def test_close_is_noop(self, client: Any) -> None:
        await client.close()  # Should not raise


class TestTheTreeIsATree:
    @pytest.mark.asyncio
    async def test_a_small_fleet_is_all_roots(self) -> None:
        """Fewer nodes than roots and every one sits on the border router.

        The degenerate case is worth pinning: a three-node dev scenario should
        not grow a contrived two-hop chain just to prove the client can.
        """
        client = MockTopologyClient(get_node_ipv6s=lambda: _ids(MOCK_ROOT_COUNT))
        entries = await client.get_routing_graph()
        assert all(e.parent_ipv6_addrs == [] for e in entries)

    @pytest.mark.asyncio
    async def test_a_fleet_has_exactly_the_declared_number_of_roots(self) -> None:
        client = MockTopologyClient(get_node_ipv6s=lambda: _ids(105))
        entries = await client.get_routing_graph()
        roots = [e for e in entries if not e.parent_ipv6_addrs]
        assert len(roots) == MOCK_ROOT_COUNT

    @pytest.mark.asyncio
    async def test_most_of_the_fleet_routes_through_another_node(self) -> None:
        client = MockTopologyClient(get_node_ipv6s=lambda: _ids(105))
        entries = await client.get_routing_graph()
        relayed = [e for e in entries if e.parent_ipv6_addrs]
        assert len(relayed) == 105 - MOCK_ROOT_COUNT

    @pytest.mark.asyncio
    async def test_the_graph_is_acyclic_and_every_parent_is_a_member(self) -> None:
        """Walking parents from any node reaches the border router.

        A cycle here would hang the depth walk in the rollout orchestrator
        rather than fail it, which is the worst way for a mock to be wrong.
        """
        client = MockTopologyClient(get_node_ipv6s=lambda: _ids(105))
        entries = await client.get_routing_graph()
        parent_of = {e.node_ipv6: (e.parent_ipv6_addrs[0] if e.parent_ipv6_addrs else None) for e in entries}

        for node in parent_of:
            seen = {node}
            cursor: str | None = node
            while (cursor := parent_of[cursor]) is not None:
                assert cursor in parent_of, f"{cursor} is a parent but not a node"
                assert cursor not in seen, f"cycle reaching {cursor}"
                seen.add(cursor)

    @pytest.mark.asyncio
    async def test_the_fleet_is_several_hops_deep(self) -> None:
        """Depth is the property the rollout orchestrator sorts on."""
        client = MockTopologyClient(get_node_ipv6s=lambda: _ids(105))
        entries = await client.get_routing_graph()
        parent_of = {e.node_ipv6: (e.parent_ipv6_addrs[0] if e.parent_ipv6_addrs else None) for e in entries}

        def depth(node: str) -> int:
            hops = 0
            cursor = parent_of[node]
            while cursor is not None:
                hops += 1
                cursor = parent_of[cursor]
            return hops

        depths = {depth(n) for n in parent_of}
        assert max(depths) >= 3, f"105 nodes should be several hops deep, got depths {sorted(depths)}"

    @pytest.mark.asyncio
    async def test_children_hang_off_the_documented_parent(self) -> None:
        """The parent rule is arithmetic on sorted position, and fixtures rely on it.

        An end-to-end fleet test can pick an offline trio as a relay plus two of
        its children by computing this. If the rule changes, that frame stops
        describing a subtree and the problem-list assertion built on it becomes
        a coincidence.
        """
        ids = _ids(105)
        client = MockTopologyClient(get_node_ipv6s=lambda: ids)
        entries = {e.node_ipv6: e for e in await client.get_routing_graph()}

        for index, node in enumerate(ids[MOCK_ROOT_COUNT:], start=MOCK_ROOT_COUNT):
            expected_parent = ids[(index - MOCK_ROOT_COUNT) // MOCK_BRANCHING]
            assert entries[node].parent_ipv6_addrs[0] == expected_parent

    @pytest.mark.asyncio
    async def test_a_backup_parent_is_offered_where_one_exists(self) -> None:
        """Real Wi-SUN lists parents by preference; the join must use only the first.

        ``build_topology_links`` documents that it never falls through to a
        backup route, and in mock mode nothing exercised that because there were
        no backups to ignore.
        """
        ids = _ids(105)
        client = MockTopologyClient(get_node_ipv6s=lambda: ids)
        entries = await client.get_routing_graph()

        with_backup = [e for e in entries if len(e.parent_ipv6_addrs) > 1]
        assert with_backup, "no node offers a backup parent"
        for entry in with_backup:
            assert entry.parent_ipv6_addrs[0] != entry.parent_ipv6_addrs[1]
            assert entry.node_ipv6 not in entry.parent_ipv6_addrs


class TestStability:
    @pytest.mark.asyncio
    async def test_the_same_registry_gives_the_same_graph(self) -> None:
        """Polled every few seconds. A graph that reshuffles is a UI that flickers."""
        ids = _ids(40)
        client = MockTopologyClient(get_node_ipv6s=lambda: ids)
        first = await client.get_routing_graph()
        second = await client.get_routing_graph()
        assert first == second

    @pytest.mark.asyncio
    async def test_lfn_flag_belongs_to_the_node_not_the_poll(self) -> None:
        """Not a ``random.choice`` per call, which would flicker a node between
        Limited-Function and full-function while nothing about it changed."""
        ids = _ids(40)
        client = MockTopologyClient(get_node_ipv6s=lambda: ids)
        first = {e.node_ipv6: e.is_leaf for e in await client.get_routing_graph()}
        second = {e.node_ipv6: e.is_leaf for e in await client.get_routing_graph()}
        assert first == second

    @pytest.mark.asyncio
    async def test_lfn_flag_survives_a_new_client(self) -> None:
        """Stable across processes too, so a gateway restart does not re-roll the
        fleet. Rules out a ``hash()``-based scheme, which is salted per process."""
        ids = _ids(40)
        one = {e.node_ipv6: e.is_leaf for e in await MockTopologyClient(lambda: ids).get_routing_graph()}
        two = {e.node_ipv6: e.is_leaf for e in await MockTopologyClient(lambda: ids).get_routing_graph()}
        assert one == two

    @pytest.mark.asyncio
    async def test_some_nodes_are_lfn_and_some_are_not(self) -> None:
        ids = _ids(105)
        entries = await MockTopologyClient(lambda: ids).get_routing_graph()
        flags = {e.is_leaf for e in entries}
        assert flags == {True, False}, "a fleet of one kind of node exercises nothing"

    @pytest.mark.asyncio
    async def test_no_lfn_is_ever_a_parent(self) -> None:
        """A Limited Function Node does not route for other nodes. A mock that
        parents children on one describes a mesh that cannot exist."""
        ids = _ids(105)
        entries = await MockTopologyClient(lambda: ids).get_routing_graph()
        lfns = {e.node_ipv6 for e in entries if e.is_leaf}
        parents = {p for e in entries for p in e.parent_ipv6_addrs}
        assert lfns & parents == set()


class _FakeIface:
    """Stands in for the wsbrd D-Bus proxy interface.

    ``dbus-fast`` builds its proxy from introspection, so a property the running
    wsbrd does not expose is simply not an attribute. ``has_version=False``
    reproduces that — an ``AttributeError``, not a D-Bus error.
    """

    def __init__(self, *, has_version: bool = True) -> None:
        self.routing_graph_reads = 0
        self.version_reads = 0
        if has_version:
            self.get_rcp_api_version = self._get_rcp_api_version

    async def get_routing_graph(self) -> list[Any]:
        self.routing_graph_reads += 1
        return []

    async def _get_rcp_api_version(self) -> tuple[int, int, int]:
        self.version_reads += 1
        return (2, 20, 1)


@pytest.fixture
def dbus_client(monkeypatch: Any) -> Any:
    """A DBusTopologyClient whose ``_iface()`` returns a fake, not a bus."""

    def _build(iface: Any) -> Any:
        client = DBusTopologyClient(WsbrdBus())

        async def _iface() -> Any:
            return iface

        monkeypatch.setattr(client, "_iface", _iface)
        return client

    return _build


class TestRcpApiVersion:
    """wsbrd v2.10 added ``RcpApiVersion``; v2.7 has no such property.

    Which RCP firmware a gateway runs is otherwise invisible from the server —
    it is a bench-flashed part with no OTA path — so this is how a log names
    the RCP's HIF API version. Both wsbrd versions are supported, so it must
    stay quiet on v2.7, where the property is absent.
    """

    @pytest.mark.asyncio
    async def test_reads_the_version_as_a_tuple(self, dbus_client: Any) -> None:
        client = dbus_client(_FakeIface())
        assert await client._read_rcp_api_version() == (2, 20, 1)

    @pytest.mark.asyncio
    async def test_absent_property_is_none_not_an_error(self, dbus_client: Any) -> None:
        client = dbus_client(_FakeIface(has_version=False))
        assert await client._read_rcp_api_version() is None

    @pytest.mark.asyncio
    async def test_logged_once_however_many_times_we_poll(self, dbus_client: Any, caplog: Any) -> None:
        iface = _FakeIface()
        client = dbus_client(iface)
        with caplog.at_level("INFO", logger="src.mesh.border_router.wsbrd_dbus"):
            for _ in range(5):
                await client.get_routing_graph()
        assert iface.routing_graph_reads == 5
        assert iface.version_reads == 1
        assert sum("RCP HIF API version 2.20.1" in r.getMessage() for r in caplog.records) == 1

    @pytest.mark.asyncio
    async def test_old_wsbrd_is_not_retried_every_poll(self, dbus_client: Any) -> None:
        """A wsbrd without the property will never grow it on this connection."""
        iface = _FakeIface(has_version=False)
        client = dbus_client(iface)
        for _ in range(3):
            await client.get_routing_graph()
        assert iface.routing_graph_reads == 3
        assert iface.version_reads == 0

    @pytest.mark.asyncio
    async def test_a_reconnect_logs_again(self, dbus_client: Any) -> None:
        iface = _FakeIface()
        client = dbus_client(iface)
        await client.get_routing_graph()
        await client.close()
        await client.get_routing_graph()
        assert iface.version_reads == 2


class _GraphIface:
    """A fake wsbrd interface serving a RoutingGraph in its raw D-Bus shape."""

    def __init__(self, graph: list[tuple[str, bool, list[str]]]) -> None:
        self._graph = [
            (ipaddress.IPv6Address(node).packed, is_lfn, [ipaddress.IPv6Address(p).packed for p in parents])
            for node, is_lfn, parents in graph
        ]

    async def get_routing_graph(self) -> list[Any]:
        return self._graph


class TestRoutedNodes:
    """The routed nodes, named by the MAC the firmware registers with.

    The pair is a real one, read off a development gateway: the gateway
    polled ``fd12:3456::200:5eef:1000:d`` for ``00:00:5E:EF:10:00:00:0D``.
    """

    BR = "fd12:3456::1"
    NODE = "fd12:3456::200:5eef:1000:d"
    CHILD = "fd12:3456::200:5eef:1000:1"

    @pytest.mark.asyncio
    async def test_the_mac_is_the_address_suffix_with_the_ul_bit_flipped(self, dbus_client: Any) -> None:
        client = dbus_client(_GraphIface([(self.BR, False, []), (self.NODE, False, [self.BR])]))
        assert await client.get_routed_nodes() == [RoutedNode(mac="00:00:5E:EF:10:00:00:0D", ipv6=self.NODE)]

    @pytest.mark.asyncio
    async def test_every_parented_entry_is_listed_at_any_depth(self, dbus_client: Any) -> None:
        client = dbus_client(
            _GraphIface([(self.BR, False, []), (self.NODE, False, [self.BR]), (self.CHILD, True, [self.NODE])])
        )
        macs = [n.mac for n in await client.get_routed_nodes()]
        assert macs == ["00:00:5E:EF:10:00:00:0D", "00:00:5E:EF:10:00:00:01"]

    @pytest.mark.asyncio
    async def test_the_border_router_is_not_a_node(self, dbus_client: Any) -> None:
        client = dbus_client(_GraphIface([(self.BR, False, [])]))
        assert await client.get_routed_nodes() == []

    @pytest.mark.asyncio
    async def test_dbus_unavailable_is_no_nodes(self, dbus_client: Any) -> None:
        class _Dead:
            async def get_routing_graph(self) -> list[Any]:
                raise ConnectionError("no bus")

        assert await dbus_client(_Dead()).get_routed_nodes() == []


class _WisunIface:
    """A fake wsbrd interface serving the network name and size properties.

    dbus-fast builds its proxy from introspection, so a property an older wsbrd
    does not expose is not an attribute at all: ``has_size=False`` reproduces
    that.
    """

    def __init__(self, name: str = "Lab-Net-3", size: str = "MEDIUM", *, has_size: bool = True) -> None:
        self._name = name
        self._size = size
        if has_size:
            self.get_wisun_size = self._get_wisun_size

    async def get_wisun_network_name(self) -> str:
        return self._name

    async def _get_wisun_size(self) -> str:
        return self._size


class TestWisunRunningValues:
    """The name and size the running wsbrd is using.

    wsbrd reads its config file only at start, so after a hand edit the file
    and the running radio disagree; these two properties are the running half.
    wsbrd registers on D-Bus only after its config and storage checks pass, so
    "no answer" also means "not running on these settings".
    """

    @pytest.mark.asyncio
    async def test_reads_both_values_through_one_interface(self, monkeypatch: Any) -> None:
        client = DBusTopologyClient(WsbrdBus())
        fetches = 0

        async def _iface() -> Any:
            nonlocal fetches
            fetches += 1
            return _WisunIface("Lab-Net-3", "MEDIUM")

        monkeypatch.setattr(client, "_iface", _iface)
        assert await client.get_wisun_running_values() == WisunRunningValues(network_name="Lab-Net-3", size="MEDIUM")
        assert fetches == 1

    @pytest.mark.asyncio
    async def test_dbus_absent_is_none(self, monkeypatch: Any) -> None:
        client = DBusTopologyClient(WsbrdBus())

        async def _no_bus() -> Any:
            raise ConnectionError("no wsbrd on the bus")

        monkeypatch.setattr(client, "_iface", _no_bus)
        assert await client.get_wisun_running_values() is None

    @pytest.mark.asyncio
    async def test_a_property_this_wsbrd_lacks_is_none_alone(self, dbus_client: Any) -> None:
        client = dbus_client(_WisunIface("Lab-Net-3", has_size=False))
        assert await client.get_wisun_running_values() == WisunRunningValues(network_name="Lab-Net-3", size=None)

    @pytest.mark.asyncio
    async def test_a_hung_wsbrd_is_none_after_the_timeout(self, dbus_client: Any) -> None:
        class _Hung(_WisunIface):
            async def get_wisun_network_name(self) -> str:
                await asyncio.sleep(60)
                return "never"

        client = dbus_client(_Hung())
        assert await client.get_wisun_running_values(timeout_s=0.05) is None
