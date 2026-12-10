# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""
Integration test fixtures for hybrid mock system and integration testing.
"""

from collections.abc import AsyncGenerator
from typing import Any

import pytest_asyncio

from tests.integration.fixtures.mock_coap_server import MockNodeCoAPServer
from tests.integration.fixtures.mock_hybrid_setup import (
    create_hybrid_mock_nodes,
    stop_hybrid_mock_nodes,
)
from tests.integration.fixtures.simple_mock_node import SimpleMockNode


@pytest_asyncio.fixture
async def hybrid_mock_setup() -> AsyncGenerator[Any, None]:
    """
    Pytest fixture that creates hybrid mock setup and cleans up after test.

    Usage:
        @pytest.mark.asyncio
        async def test_with_hybrid_mock(hybrid_mock_setup) -> None:
            servers, mock_transport = hybrid_mock_setup
            # ... test code ...
    """
    # Create 2 mock nodes
    servers, mock_transport = await create_hybrid_mock_nodes(node_count=2)

    yield servers, mock_transport

    # Cleanup
    await stop_hybrid_mock_nodes(servers)


@pytest_asyncio.fixture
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
    server = MockNodeCoAPServer(node, port=15700)
    await server.start()

    yield server, node, 15700

    await server.stop()
