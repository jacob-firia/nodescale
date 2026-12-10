# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""
Hybrid Mock Setup Utilities

Provides helper functions to set up the hybrid mock system (CoAP servers + UDP transport)
for testing and demo mode.
"""

import logging
from collections.abc import AsyncGenerator
from typing import Any

from tests.integration.fixtures.mock_coap_server import MockNodeCoAPServer
from tests.integration.fixtures.simple_mock_node import SimpleMockNode

from src.mesh.udp_transport import MockUDPTransport

log = logging.getLogger(__name__)


async def create_hybrid_mock_nodes(
    node_count: int = 2,
    base_port: int = 15700,
    enable_discovery: bool = False,  # noqa: FBT001, FBT002
) -> tuple[list[MockNodeCoAPServer], MockUDPTransport]:
    """
    Create hybrid mock nodes (CoAP servers + UDP transport) for testing/demo.

    Each mock node runs as a separate CoAP server on a unique port.
    Simplified to use SimpleMockNode - build incrementally as E2E scenarios require
    additional node types (alarming, intermittent, etc.).

    Args:
        node_count: Number of mock nodes to create
        base_port: Starting port number for CoAP servers
        enable_discovery: Enable UDP auto-discovery (default: False)

    Returns:
        Tuple of (list of MockNodeCoAPServer instances, MockUDPTransport instance)
    """
    servers = []
    mock_transport = MockUDPTransport()
    port = base_port

    for i in range(node_count):
        device_id = f"mock-node-{i + 1}"
        mac = f"AA:BB:CC:DD:{i:02X}:{i:02X}"

        # Create simple mock node
        node = SimpleMockNode(device_id, mac)

        # Create CoAP server on unique port
        server = MockNodeCoAPServer(node, port=port, enable_discovery=enable_discovery)
        await server.start()

        # Register with UDP transport (for UDP6RPC testing)
        mock_transport.register_node(("::1", port), node)

        log.info(f"Started mock node '{device_id}' (MAC: {mac}) on port {port}")

        servers.append(server)
        port += 1

    log.info(f"✅ Created {len(servers)} hybrid mock nodes (ports {base_port}-{port - 1})")

    return servers, mock_transport


async def stop_hybrid_mock_nodes(servers: list[MockNodeCoAPServer]) -> None:
    """
    Stop all hybrid mock node servers.

    Args:
        servers: List of MockNodeCoAPServer instances to stop
    """
    log.info(f"Stopping {len(servers)} hybrid mock nodes...")

    for server in servers:
        try:
            await server.stop()
        except Exception:
            log.exception("Error stopping mock server")

    log.info("✅ All hybrid mock nodes stopped")


# Pytest fixture for easy use in tests
import pytest  # noqa: E402


@pytest.fixture
async def hybrid_mock_setup() -> AsyncGenerator[Any, None]:
    """
    Pytest fixture that creates hybrid mock setup and cleans up after test.

    Usage:
        @pytest.mark.asyncio
        async def test_with_hybrid_mock(hybrid_mock_setup) -> None:
            servers, mock_transport = hybrid_mock_setup
            # servers: List[MockNodeCoAPServer]
            # mock_transport: MockUDPTransport
    """
    # Create 2 mock nodes
    servers, mock_transport = await create_hybrid_mock_nodes(node_count=2)

    yield servers, mock_transport

    # Cleanup
    await stop_hybrid_mock_nodes(servers)


@pytest.fixture
async def single_mock_node() -> AsyncGenerator[Any, None]:
    """
    Pytest fixture that creates a single mock node.

    Usage:
        @pytest.mark.asyncio
        async def test_with_single_node(single_mock_node) -> None:
            server, node, port = single_mock_node
            # server: MockNodeCoAPServer
            # node: SimpleMockNode instance
            # port: Port number (15700)
    """
    node = SimpleMockNode("test-node", "AA:BB:CC:DD:EE:FF")
    server = MockNodeCoAPServer(node, port=15700, enable_discovery=False)
    await server.start()

    yield server, node, 15700

    await server.stop()
