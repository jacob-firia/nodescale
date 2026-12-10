# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The registry is topped up from the border router's routing graph.

Registration needs a multicast advertisement to reach a node and an
unacknowledged datagram to come back, so a deep node can go a long time without
the gateway knowing it exists, and a router that never registers is never
polled. A seeded node enters OFFLINE — it exists, nothing has answered yet — so
the offline retry reaches it, and it comes online the way any node recovers.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import aiocoap.error
import pytest

from src.core.devices.use_cases.property_sync_manager import CommandsManager
from src.mesh.border_router.contract import RoutedNode
from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import DEFAULT_MESH_ID

pytestmark = pytest.mark.unit

MAC = "00:00:5E:EF:10:00:00:0D"
ADDR = "fd12:3456::200:5eef:1000:d"


@pytest.fixture
def gateway() -> MeshGateway:
    rpc: Any = MagicMock()
    rpc.send_rpc_with_timeout = AsyncMock(side_effect=aiocoap.error.ConRetransmitsExceeded)
    udp_rpc: Any = MagicMock()
    udp_rpc.register_handler = MagicMock()
    return MeshGateway(
        rpc=rpc,
        udp_rpc=udp_rpc,
        mesh_config={"rpc_timeout": 1.0, "advertisement_interval": 10, "offline_timeout": 30},
        sync_manager_factory=CommandsManager().create_mesh_sync_manager,
    )


def test_an_unknown_routed_node_is_added_offline_at_its_routed_address(gateway: MeshGateway) -> None:
    assert gateway.seed_routed_nodes([RoutedNode(mac=MAC, ipv6=ADDR)]) == 1

    twin = gateway.registered_nodes[MAC]
    assert twin.status is ConnectionStatus.OFFLINE
    assert twin.uri == f"coap://[{ADDR}]:5683"
    assert twin.needs_full_read is True
    assert gateway.nodes_by_uri[twin.uri] is twin


def test_a_known_node_is_left_alone(gateway: MeshGateway) -> None:
    """Registration is the authority for a node's address and state."""
    gateway.seed_routed_nodes([RoutedNode(mac=MAC, ipv6=ADDR)])
    twin = gateway.registered_nodes[MAC]
    twin.mark_online()

    assert gateway.seed_routed_nodes([RoutedNode(mac=MAC, ipv6="fd12:3456::99")]) == 0
    assert gateway.registered_nodes[MAC] is twin
    assert twin.status is ConnectionStatus.ONLINE
    assert twin.uri == f"coap://[{ADDR}]:5683"


async def test_a_seeded_node_is_polled_on_the_next_cycle(gateway: MeshGateway) -> None:
    """Never attempted, so its offline retry is already due."""
    gateway.seed_routed_nodes([RoutedNode(mac=MAC, ipv6=ADDR)])

    await gateway.poll_all_once()

    gateway.rpc.send_rpc_with_timeout.assert_awaited_once()
    assert gateway.rpc.send_rpc_with_timeout.await_args.args[0] == f"coap://[{ADDR}]:5683"


async def test_a_seeded_node_that_answers_comes_online(gateway: MeshGateway) -> None:
    gateway.seed_routed_nodes([RoutedNode(mac=MAC, ipv6=ADDR)])
    gateway.rpc.send_rpc_with_timeout.side_effect = None
    gateway.rpc.send_rpc_with_timeout.return_value = {}
    transitions: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []
    gateway.register_status_change_observer(lambda mac, old, new: transitions.append((mac, old, new)))

    await gateway.poll_all_once()

    assert gateway.registered_nodes[MAC].status is ConnectionStatus.ONLINE
    assert transitions == [(MAC, ConnectionStatus.OFFLINE, ConnectionStatus.ONLINE)]


async def test_registration_of_a_seeded_node_takes_its_address_and_leaves_it_offline(
    gateway: MeshGateway,
) -> None:
    """Registration is the authority for the address; only an answer brings it online."""
    gateway.seed_routed_nodes([RoutedNode(mac=MAC, ipv6=ADDR)])

    await gateway.handle_registration(("fd12:3456::abcd", 2113), [MAC])

    twin = gateway.registered_nodes[MAC]
    assert twin.status is ConnectionStatus.OFFLINE
    assert twin.uri == "coap://[fd12:3456::abcd]:5683"


async def test_an_offline_retry_makes_one_attempt(gateway: MeshGateway) -> None:
    """The node is retried on its own interval; a second full budget would only hold the sweep."""
    gateway.seed_routed_nodes([RoutedNode(mac=MAC, ipv6=ADDR)])

    await gateway.poll_all_once()

    assert gateway.rpc.send_rpc_with_timeout.await_args.kwargs["probe"] is True


async def test_an_online_poll_keeps_the_lost_ack_retry(gateway: MeshGateway) -> None:
    gateway.seed_routed_nodes([RoutedNode(mac=MAC, ipv6=ADDR)])
    gateway.registered_nodes[MAC].mark_online()

    await gateway.poll_all_once()

    assert gateway.rpc.send_rpc_with_timeout.await_args.kwargs["probe"] is False


class _StopLoopError(Exception):
    pass


async def test_the_service_seeds_at_once_then_on_its_interval(
    gateway: MeshGateway, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.mesh import service as service_module

    routed_nodes = AsyncMock(return_value=[RoutedNode(mac=MAC, ipv6=ADDR)])
    slept: list[float] = []

    async def _sleep(seconds: float) -> None:
        slept.append(seconds)
        if len(slept) == 2:
            raise _StopLoopError

    monkeypatch.setattr(service_module, "sleep", _sleep)

    with pytest.raises(_StopLoopError):
        await service_module.MeshService._seed_routed_nodes_periodically(gateway, routed_nodes, DEFAULT_MESH_ID)

    assert gateway.registered_nodes[MAC].mesh_id == DEFAULT_MESH_ID
    assert routed_nodes.await_count == 2
    assert slept == [service_module.ROUTED_NODE_SEED_INTERVAL_SEC] * 2
