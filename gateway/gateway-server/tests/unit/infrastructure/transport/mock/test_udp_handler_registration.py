# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Test that multiple nodes can register handlers on separate UDP RPC instances."""

import asyncio
from collections.abc import Generator
from typing import Any

import pytest

from src.simulation.mock.mesh_bus import InMemoryMeshBus, MockUDP6RPC


@pytest.fixture(autouse=True)
def reset_bus() -> Generator[Any, None, None]:
    """Reset the singleton bus before each test."""
    InMemoryMeshBus.reset()
    yield
    InMemoryMeshBus.reset()


@pytest.mark.asyncio
async def test_multiple_nodes_receive_multicast() -> None:
    """Each node should receive multicast messages independently."""
    received = []

    async def handler_1(_remote_addr: Any, args: Any) -> None:
        received.append(("node1", args))

    async def handler_2(_remote_addr: Any, args: Any) -> None:
        received.append(("node2", args))

    async def handler_3(_remote_addr: Any, args: Any) -> None:
        received.append(("node3", args))

    # Create 3 separate UDP RPC instances (like simple_mock_net does)
    udp1 = await MockUDP6RPC.create_server(bind=("::", 2112), reuse_addr=True, multicast_group="ff03::1")
    udp2 = await MockUDP6RPC.create_server(bind=("::", 2112), reuse_addr=True, multicast_group="ff03::1")
    udp3 = await MockUDP6RPC.create_server(bind=("::", 2112), reuse_addr=True, multicast_group="ff03::1")

    # Register handlers
    udp1.register_handler("advertisement", handler_1)
    udp2.register_handler("advertisement", handler_2)
    udp3.register_handler("advertisement", handler_3)

    # Gateway sends multicast
    gateway_udp = await MockUDP6RPC.create_server(bind=("::", 2113))
    await gateway_udp.send_rpc(
        "udp://[ff03::1]:2112",
        "advertisement",
        ["hash123", 12345, 0, 5.0],
        multicast=True,
    )

    # Allow tasks to execute
    await asyncio.sleep(0.1)

    # All 3 nodes should have received the message
    assert len(received) == 3
    assert ("node1", ["hash123", 12345, 0, 5.0]) in received
    assert ("node2", ["hash123", 12345, 0, 5.0]) in received
    assert ("node3", ["hash123", 12345, 0, 5.0]) in received


@pytest.mark.asyncio
async def test_shared_udp_multiple_handlers() -> None:
    """When multiple handlers register on same UDP RPC, all handlers are called.

    MockNetwork's nodes all share one UDP RPC, so a function name carries
    multiple handlers.
    """
    received = []

    async def handler_1(_remote_addr: Any, args: Any) -> None:
        received.append(("node1", args))

    async def handler_2(_remote_addr: Any, args: Any) -> None:
        received.append(("node2", args))

    async def handler_3(_remote_addr: Any, args: Any) -> None:
        received.append(("node3", args))

    # Create ONE shared UDP RPC (like MockNetwork does)
    shared_udp = await MockUDP6RPC.create_server(bind=("::", 2112), reuse_addr=True, multicast_group="ff03::1")

    # All nodes register on the SAME instance (now supported!)
    shared_udp.register_handler("advertisement", handler_1)
    shared_udp.register_handler("advertisement", handler_2)
    shared_udp.register_handler("advertisement", handler_3)

    # Gateway sends multicast
    gateway_udp = await MockUDP6RPC.create_server(bind=("::", 2113))
    await gateway_udp.send_rpc(
        "udp://[ff03::1]:2112",
        "advertisement",
        ["hash123", 12345, 0, 5.0],
        multicast=True,
    )

    # Allow tasks to execute
    await asyncio.sleep(0.1)

    # FIX: All 3 handlers receive the message
    assert len(received) == 3, f"Expected 3 (all handlers), got {len(received)}: {received}"
    assert ("node1", ["hash123", 12345, 0, 5.0]) in received
    assert ("node2", ["hash123", 12345, 0, 5.0]) in received
    assert ("node3", ["hash123", 12345, 0, 5.0]) in received
