# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""
Core integration tests for hybrid mock system.

Tests the essential functionality: CoAP protocol, polling, feature set updates,
and multi-node scenarios.
"""

import asyncio
from collections.abc import AsyncGenerator
from typing import Any, cast

import aiocoap
import cbor2
import pytest

from src.mesh.coap_rpc import CoAPRPC
from src.mesh.features_desc import NODE_SET
from src.mesh.service import MeshService
from src.mesh.udp6_rpc import UDP6RPC
from tests.integration.fixtures.mock_coap_server import MockNodeCoAPServer
from tests.integration.fixtures.simple_mock_node import SimpleMockNode


# Pytest fixture for CoAPRPC with proper cleanup
@pytest.fixture
async def coap_rpc_server() -> AsyncGenerator[Any, None]:
    """Create a CoAPRPC server with proper cleanup and port release."""
    rpc = await CoAPRPC.create_server(bind=("::1", 0))  # Use dynamic port
    yield rpc
    # Cleanup - shutdown context and wait for OS to release ports
    if rpc._context:
        await rpc._context.shutdown()
    await asyncio.sleep(0.5)  # Wait for OS to release websocket port


@pytest.fixture
async def mesh_service_fixture() -> AsyncGenerator[Any, None]:
    """Create a MeshService with proper cleanup."""
    rpc = await CoAPRPC.create_server(bind=("::1", 0))  # Dynamic port for CoAP
    udp_rpc = await UDP6RPC.create_server(bind=("::1", 0))  # Dynamic port for UDP
    mesh_service = MeshService(rpc, udp_rpc, multicast_address="[::1]:2112")
    await mesh_service.start()

    yield mesh_service

    # Proper cleanup
    await mesh_service.stop()
    if rpc._context:
        await rpc._context.shutdown()
    # Wait for all sockets to be released
    await asyncio.sleep(1.0)


class TestCoAPProtocol:
    """Test CoAP protocol communication with mock nodes."""

    @pytest.mark.asyncio
    async def test_mock_node_responds_to_coap_get(self) -> None:
        """Mock node should respond to CoAP GET with CBOR-encoded state."""
        node = SimpleMockNode("test-node", "AA:BB:CC:DD:EE:FF")
        server = MockNodeCoAPServer(node, port=15700, enable_discovery=False)
        await server.start()

        try:
            # Create CoAP client
            protocol = await aiocoap.Context.create_client_context()

            # Send GET request (via POST to /rpc endpoint)
            cbor_payload = cbor2.dumps(["get", []])
            request = aiocoap.Message(code=aiocoap.POST, uri="coap://[::1]:15700/rpc", payload=cbor_payload)

            response = await protocol.request(request).response

            # Verify successful response
            assert response.code.is_successful()

            # Decode CBOR response
            data = cast("dict[str, Any]", cbor2.loads(response.payload))

            # Verify structure
            assert "envsns" in data
            assert NODE_SET in data

            # Verify envsns data
            assert data["envsns"]["air_temp"] == 25.0

            # Verify node data
            assert "uptime" in data[NODE_SET]

        finally:
            await server.stop()

    @pytest.mark.asyncio
    async def test_mock_node_accepts_desired_properties(self) -> None:
        """Mock node should accept desired properties in GET request."""
        node = SimpleMockNode("test-node", "AA:BB:CC:DD:EE:FF")
        server = MockNodeCoAPServer(node, port=15701, enable_discovery=False)
        await server.start()

        try:
            protocol = await aiocoap.Context.create_client_context()

            # Send GET with desired properties (typical MeshGateway pattern)
            desired_props = {NODE_SET: {"ledA1": True}, "envsns": {"heater_en": True}}
            cbor_payload = cbor2.dumps(["get", [desired_props]])
            request = aiocoap.Message(code=aiocoap.POST, uri="coap://[::1]:15701/rpc", payload=cbor_payload)

            response = await protocol.request(request).response

            # Should succeed (even though SimpleMockNode ignores desired props for now)
            assert response.code.is_successful()
            data = cast("dict[str, Any]", cbor2.loads(response.payload))
            assert "envsns" in data
            assert NODE_SET in data

        finally:
            await server.stop()


class TestMeshGatewayPolling:
    """Test MeshGateway polling integration with mock nodes."""


class TestFeatureSetUpdates:
    """Test that feature set data updates correctly."""

    @pytest.mark.asyncio
    async def test_temperature_changes_reflected_in_feature_set(self) -> None:
        """Changes to mock node temperature should appear in feature set data."""
        node = SimpleMockNode("test-node", "AA:BB:CC:DD:EE:FF")
        node.set_temperature(0, 85.0)  # Set high temperature

        server = MockNodeCoAPServer(node, port=15706, enable_discovery=False)
        await server.start()

        try:
            protocol = await aiocoap.Context.create_client_context()

            # Poll node
            cbor_payload = cbor2.dumps(["get", []])
            request = aiocoap.Message(code=aiocoap.POST, uri="coap://[::1]:15706/rpc", payload=cbor_payload)

            response = await protocol.request(request).response
            data = cast("dict[str, Any]", cbor2.loads(response.payload))

            # Verify high temperature reflected
            temp = data["envsns"]["air_temp"]
            assert temp == 85.0, f"Expected temp 85.0, got {temp}"

        finally:
            await server.stop()

    @pytest.mark.asyncio
    async def test_system_temp_present_in_node_set(self) -> None:
        """Node feature set should include sysTmp."""
        node = SimpleMockNode("test-node", "AA:BB:CC:DD:EE:FF")

        server = MockNodeCoAPServer(node, port=15707, enable_discovery=False)
        await server.start()

        try:
            protocol = await aiocoap.Context.create_client_context()

            cbor_payload = cbor2.dumps(["get", []])
            request = aiocoap.Message(code=aiocoap.POST, uri="coap://[::1]:15707/rpc", payload=cbor_payload)

            response = await protocol.request(request).response
            data = cast("dict[str, Any]", cbor2.loads(response.payload))

            # Verify system temperature is present
            assert "sysTmp" in data[NODE_SET]
            assert data[NODE_SET]["sysTmp"] == 30.0

        finally:
            await server.stop()


class TestSOREUSEADDR:
    """Test that SO_REUSEADDR allows multiple mock nodes on same UDP port."""
