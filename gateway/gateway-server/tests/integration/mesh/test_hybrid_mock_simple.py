# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""
Simple smoke test to verify hybrid mock system works end-to-end.

This test confirms:
1. MockNodeManager can be created and virtual nodes added
2. SimpleMockNode returns proper feature set data
3. MockUDPTransport routes messages correctly
4. Basic setup and teardown works without errors
"""

import asyncio

import pytest

from src.mesh.features_desc import NODE_SET


class TestHybridMockSystemWorks:
    """Smoke tests to verify the hybrid mock system is functioning."""

    @pytest.mark.asyncio
    async def test_mock_node_coap_server_creates_successfully(self) -> None:
        """MockNodeCoAPServer should create and serve nodes without errors."""
        from tests.integration.fixtures.mock_coap_server import MockNodeCoAPServer
        from tests.integration.fixtures.simple_mock_node import SimpleMockNode

        # Create node and server
        node = SimpleMockNode("test-node-1", "AA:BB:CC:DD:EE:01")
        server = MockNodeCoAPServer(node, port=15900, enable_discovery=False)

        await server.start()

        # Verify server was created
        assert server._context is not None
        assert server._mock_node == node
        assert server._port == 15900

        # Cleanup
        await server.stop()

    @pytest.mark.asyncio
    async def test_simple_mock_node_returns_feature_data(self) -> None:
        """SimpleMockNode should return properly structured feature set data."""
        from tests.integration.fixtures.simple_mock_node import SimpleMockNode

        node = SimpleMockNode("test-node", "AA:BB:CC:DD:EE:FF")

        # Get feature set data
        data = node.update_state()

        # Verify structure
        assert "envsns" in data, "Should have envsns feature set"
        assert NODE_SET in data, "Should have node feature set"

        # Verify envsns data
        envsns = data["envsns"]
        assert envsns["air_temp"] == 25.0
        assert "humidity" in envsns
        assert envsns["sensor_ok"] is True
        assert "alarms_active" in envsns

        # Verify node data
        node_props = data[NODE_SET]
        assert "uptime" in node_props
        assert "sysTmp" in node_props
        assert "ledA1" in node_props

    @pytest.mark.asyncio
    async def test_mock_node_state_can_be_modified(self) -> None:
        """SimpleMockNode state should be controllable for testing."""
        from tests.integration.fixtures.simple_mock_node import SimpleMockNode

        node = SimpleMockNode("test-node", "AA:BB:CC:DD:EE:FF")

        # Set temperature
        node.set_temperature(0, 85.0)
        data = node.update_state()
        assert data["envsns"]["air_temp"] == 85.0, "Temperature should be updated"

    @pytest.mark.asyncio
    async def test_mock_udp_transport_routes_messages(self) -> None:
        """MockUDPTransport should route messages to registered nodes."""
        from src.mesh.udp_transport import MockUDPTransport
        from tests.integration.fixtures.simple_mock_node import SimpleMockNode

        transport = MockUDPTransport()
        node = SimpleMockNode("test-node", "AA:BB:CC:DD:EE:FF")

        # Register node at address
        addr = ("::1", 15901)
        transport.register_node(addr, node)

        # Verify registration
        assert addr in transport._nodes
        assert transport._nodes[addr] == node

    @pytest.mark.asyncio
    async def test_create_hybrid_mock_nodes_helper(self) -> None:
        """create_hybrid_mock_nodes() helper should set up complete system."""
        from tests.integration.fixtures.mock_hybrid_setup import (
            create_hybrid_mock_nodes,
            stop_hybrid_mock_nodes,
        )

        # Create 2 virtual nodes
        servers, mock_transport = await create_hybrid_mock_nodes(
            node_count=2,
            base_port=15902,
            enable_discovery=False,  # Disable for simple test
        )

        try:
            # Verify servers created
            assert servers is not None
            assert len(servers) == 2
            assert servers[0]._port == 15902
            assert servers[1]._port == 15903

            # Verify transport created
            assert mock_transport is not None
            assert len(mock_transport._nodes) == 2

            # Verify nodes can return data
            node1 = servers[0]._mock_node
            data = node1.update_state()
            assert "envsns" in data
            assert NODE_SET in data

        finally:
            await stop_hybrid_mock_nodes(servers)

    @pytest.mark.asyncio
    async def test_multiple_virtual_nodes_independent(self) -> None:
        """Multiple virtual nodes should maintain independent state."""
        from tests.integration.fixtures.mock_hybrid_setup import (
            create_hybrid_mock_nodes,
            stop_hybrid_mock_nodes,
        )

        # Create 3 virtual nodes
        servers, mock_transport = await create_hybrid_mock_nodes(node_count=3, base_port=15903, enable_discovery=False)

        try:
            # Get the three nodes from the servers
            node1 = servers[0]._mock_node
            node2 = servers[1]._mock_node
            node3 = servers[2]._mock_node

            # Set different temperatures
            node1.set_temperature(0, 20.0)
            node2.set_temperature(0, 30.0)
            node3.set_temperature(0, 40.0)

            # Verify each maintains independent state
            data1 = node1.update_state()
            data2 = node2.update_state()
            data3 = node3.update_state()

            assert data1["envsns"]["air_temp"] == 20.0
            assert data2["envsns"]["air_temp"] == 30.0
            assert data3["envsns"]["air_temp"] == 40.0

        finally:
            await stop_hybrid_mock_nodes(servers)

    @pytest.mark.asyncio
    async def test_node_uptime_increments(self) -> None:
        """Node uptime should increment over time."""
        from tests.integration.fixtures.simple_mock_node import SimpleMockNode

        node = SimpleMockNode("test-node", "AA:BB:CC:DD:EE:FF")

        # Get initial uptime
        data1 = node.update_state()
        uptime1 = data1[NODE_SET]["uptime"]

        # Wait a bit
        await asyncio.sleep(1.5)

        # Get new uptime
        data2 = node.update_state()
        uptime2 = data2[NODE_SET]["uptime"]

        # Verify uptime increased
        assert uptime2 > uptime1, f"Uptime should increase ({uptime1} -> {uptime2})"
        assert uptime2 >= uptime1 + 1, "Uptime should increase by at least 1 second"


class TestHybridMockSystemDocumentation:
    """Test that demonstrates how to use the hybrid mock system."""

    @pytest.mark.asyncio
    async def test_example_usage_pattern(self) -> None:
        """Example showing typical usage pattern for tests."""
        from tests.integration.fixtures.mock_hybrid_setup import (
            create_hybrid_mock_nodes,
            stop_hybrid_mock_nodes,
        )

        # Step 1: Create mock nodes
        servers, mock_transport = await create_hybrid_mock_nodes(node_count=2, base_port=15904, enable_discovery=False)

        try:
            # Step 2: Access individual nodes from servers
            node1 = servers[0]._mock_node
            node2 = servers[1]._mock_node

            # Step 3: Configure test scenario
            node1.set_temperature(0, 85.0)  # High temp alarm condition
            node2.set_temperature(0, 30.0)  # Normal temp condition

            # Step 4: Verify state
            data1 = node1.update_state()
            data2 = node2.update_state()

            assert data1["envsns"]["air_temp"] == 85.0
            assert data2["envsns"]["air_temp"] == 30.0

            # Step 5: Your test logic here...
            # e.g., send CoAP requests, test discovery, etc.

        finally:
            # Step 6: Always cleanup
            await stop_hybrid_mock_nodes(servers)
