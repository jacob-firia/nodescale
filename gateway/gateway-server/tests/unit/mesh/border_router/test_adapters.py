# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What each concrete adapter wraps — the zero-behaviour-change half of the seam.

The contract suite proves the adapters are interchangeable; these prove each one
is still today's pieces underneath, so a gateway built on an adapter talks to
wsbrd (or the mock) exactly as it did before the adapter existed.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.mesh.border_router.contract import RoutedNode, TopologyEntry
from src.mesh.border_router.mock import MockBorderRouterAdapter
from src.mesh.border_router.wsbrd import WsbrdBorderRouterAdapter
from src.mesh.border_router.wsbrd_dbus import DBusBorderRouterControlClient, DBusTopologyClient, WisunRunningValues
from src.mesh.border_router_control import MockBorderRouterControlClient
from src.mesh.topology_client import MockTopologyClient

pytestmark = pytest.mark.unit


class TestWsbrd:
    def test_wraps_the_dbus_clients(self) -> None:
        adapter = WsbrdBorderRouterAdapter()
        assert type(adapter._routing) is DBusTopologyClient
        assert type(adapter.network_refresh) is DBusBorderRouterControlClient

    async def test_the_routing_graph_survives_the_trip_through_the_generic_graph(self) -> None:
        """The parent view is derived back from the graph; for wsbrd that must change nothing."""
        entries = [
            TopologyEntry(node_ipv6="fd12::1", is_leaf=False, parent_ipv6_addrs=[]),
            TopologyEntry(node_ipv6="fd12::a", is_leaf=False, parent_ipv6_addrs=["fd12::1"]),
            TopologyEntry(node_ipv6="fd12::b", is_leaf=True, parent_ipv6_addrs=["fd12::a", "fd12::1"]),
            TopologyEntry(node_ipv6="fd12::c", is_leaf=False, parent_ipv6_addrs=["fd12::99"]),
        ]
        routing = AsyncMock(spec=DBusTopologyClient)
        routing.get_routing_graph.return_value = entries
        adapter = WsbrdBorderRouterAdapter(reader=routing)
        assert await adapter.topology_client.get_routing_graph() == entries

    async def test_the_transmit_counter_is_dbus_txduration(self) -> None:
        """The TX-wedge detector reads TxDuration through the adapter's counter."""
        routing = AsyncMock(spec=DBusTopologyClient)
        routing.get_tx_duration.return_value = 1234
        adapter = WsbrdBorderRouterAdapter(reader=routing)
        assert adapter.tx_counter is not None
        assert await adapter.tx_counter() == 1234

    async def test_closing_the_topology_client_closes_the_dbus_reader(self) -> None:
        routing = AsyncMock(spec=DBusTopologyClient)
        adapter = WsbrdBorderRouterAdapter(reader=routing)
        await adapter.topology_client.close()
        routing.close.assert_awaited_once()

    async def test_routed_nodes_come_from_dbus(self) -> None:
        """Routed-node seeding reads wsbrd's graph through the adapter.

        Only the D-Bus reader can derive a node's MAC from its routed address.
        A reader that answered from the generic graph alone would hand the
        seeder nothing on every wsbrd gateway, and nodes whose registration
        datagram is lost would stay unknown until their next one got through.
        """
        routing = AsyncMock(spec=DBusTopologyClient)
        routed = [RoutedNode(mac="0011223344556677", ipv6="fd12::a")]
        routing.get_routed_nodes.return_value = routed
        adapter = WsbrdBorderRouterAdapter(reader=routing)
        assert adapter.routed_nodes is not None
        assert await adapter.routed_nodes() == routed

    async def test_the_running_name_and_size_come_from_dbus(self) -> None:
        """The Wi-SUN card reads them; without them it says the radio is starting while the mesh runs."""
        routing = AsyncMock(spec=DBusTopologyClient)
        running = WisunRunningValues(network_name="Lab-Net-1", size="MEDIUM")
        routing.get_wisun_running_values.return_value = running
        adapter = WsbrdBorderRouterAdapter(reader=routing)
        assert adapter.running_values is not None
        assert await adapter.running_values() == running

    async def test_reads_and_commands_share_one_bus_connection(self) -> None:
        """The reader and the control client are one session on the system bus, not two."""
        iface = MagicMock()
        iface.get_tx_duration = AsyncMock(return_value=1)
        iface.call_ie_custom_insert = AsyncMock()
        bus = MagicMock()
        bus.introspect = AsyncMock()
        bus.get_proxy_object.return_value.get_interface.return_value = iface
        connections: list[Any] = []

        class _MessageBus:
            def __init__(self, **_kwargs: Any) -> None:
                pass

            async def connect(self) -> Any:
                connections.append(bus)
                return bus

        adapter = WsbrdBorderRouterAdapter()
        assert adapter.tx_counter is not None
        with patch("dbus_fast.aio.MessageBus", _MessageBus):
            assert await adapter.tx_counter() == 1
            assert (await adapter.network_refresh.increment_pan_version())["status"] == "success"
            assert await adapter.tx_counter() == 1
        assert connections == [bus]
        await adapter.close()
        bus.disconnect.assert_called_once_with()

    def test_rcp_manager_comes_from_the_rcp_factory_with_the_override(self) -> None:
        with patch("src.infrastructure.rcp.factory.create_rcp_manager") as factory:
            manager = WsbrdBorderRouterAdapter().create_rcp_manager(force_container=True)
        factory.assert_called_once_with(force_container=True)
        assert manager is factory.return_value

    def test_rcp_manager_default_is_auto_detect(self) -> None:
        with patch("src.infrastructure.rcp.factory.create_rcp_manager") as factory:
            WsbrdBorderRouterAdapter().create_rcp_manager()
        factory.assert_called_once_with(force_container=None)

    def test_rcp_log_source_forwards_the_resume_point(self) -> None:
        with patch("src.infrastructure.rcp.factory.create_rcp_log_source") as factory:
            WsbrdBorderRouterAdapter().create_rcp_log_source(since_unix_s=1700000000)
        factory.assert_called_once_with(since_unix_s=1700000000)


class TestMock:
    async def test_wisun_shape_offers_wsbrds_readers_with_nothing_behind_them(self) -> None:
        """It models a wsbrd field, so its detector runs (and never fires) and its seed lists no one."""
        adapter = MockBorderRouterAdapter()
        assert adapter.tx_counter is not None
        assert adapter.routed_nodes is not None
        assert await adapter.tx_counter() is None
        assert await adapter.routed_nodes() == []
        assert adapter.running_values is None

    def test_thread_shape_offers_no_wsbrd_reader(self) -> None:
        adapter = MockBorderRouterAdapter(technology="thread")
        assert (adapter.tx_counter, adapter.routed_nodes, adapter.running_values) == (None, None, None)

    def test_wraps_the_mock_clients(self) -> None:
        adapter = MockBorderRouterAdapter()
        assert type(adapter._tree) is MockTopologyClient
        assert type(adapter.network_refresh) is MockBorderRouterControlClient

    async def test_the_registry_is_read_at_each_poll_not_at_construction(self) -> None:
        """The gateway's node registry exists only after the mesh starts, which
        is after the adapter is built — so the tree must follow a source that
        fills in later."""
        registered: list[str] = []
        adapter = MockBorderRouterAdapter(registered_node_ids=lambda: list(registered))
        assert await adapter.topology_client.get_routing_graph() == []
        registered.extend(["wp_000", "wp_001"])
        assert {e.node_ipv6 for e in await adapter.topology_client.get_routing_graph()} == {"wp_000", "wp_001"}

    async def test_the_tree_survives_the_trip_through_the_generic_graph(self) -> None:
        ids = [f"wp_{i:03d}" for i in range(20)]
        adapter = MockBorderRouterAdapter(registered_node_ids=lambda: ids)
        assert await adapter.topology_client.get_routing_graph() == await adapter._tree.get_routing_graph()

    async def test_an_unbound_mock_is_an_empty_mesh(self) -> None:
        assert await MockBorderRouterAdapter().topology_client.get_routing_graph() == []
