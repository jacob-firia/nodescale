# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""
Tests for UDP transport abstraction layer.

This test file validates the UDPTransport ABC and its implementations
for the hybrid transport mock refactoring.
"""

from typing import Any

import pytest


class TestUDPTransportABC:
    """Test that UDPTransport abstract base class exists with required methods."""

    def test_udp_transport_is_abstract(self) -> None:
        """UDPTransport should be an abstract base class that cannot be instantiated."""
        # This test will fail initially because the module doesn't exist
        from src.mesh.udp_transport import UDPTransport

        # Should not be able to instantiate ABC directly
        with pytest.raises(TypeError, match="Can't instantiate abstract class"):
            UDPTransport()  # type: ignore[abstract]

    def test_udp_transport_has_sendto_method(self) -> None:
        """UDPTransport must define abstract sendto method."""
        from src.mesh.udp_transport import UDPTransport

        assert hasattr(UDPTransport, "sendto")
        assert callable(UDPTransport.sendto)

    def test_udp_transport_has_recvfrom_method(self) -> None:
        """UDPTransport must define abstract recvfrom method."""
        from src.mesh.udp_transport import UDPTransport

        assert hasattr(UDPTransport, "recvfrom")
        assert callable(UDPTransport.recvfrom)

    def test_udp_transport_has_close_method(self) -> None:
        """UDPTransport must define abstract close method."""
        from src.mesh.udp_transport import UDPTransport

        assert hasattr(UDPTransport, "close")
        assert callable(UDPTransport.close)


class TestMockUDPTransport:
    """Test MockUDPTransport implementation for in-memory message routing."""

    @pytest.mark.asyncio
    async def test_mock_transport_routes_to_registered_node(self) -> None:
        """MockUDPTransport should route messages to registered node addresses."""
        from unittest.mock import AsyncMock

        from src.mesh.udp_transport import MockUDPTransport

        # Create mock transport
        transport = MockUDPTransport()

        # Create mock node handler
        mock_node = AsyncMock()
        mock_node.handle_message = AsyncMock(return_value=b"response_data")

        # Register node at specific address
        addr = ("::1", 2113)
        transport.register_node(addr, mock_node)

        # Send message to that address
        await transport.sendto(b"test_message", addr)

        # Receive response
        data, response_addr = await transport.recvfrom()

        # Verify mock node was called with the message
        mock_node.handle_message.assert_called_once_with(b"test_message")

        # Verify response was returned
        assert data == b"response_data"
        assert response_addr == addr

    @pytest.mark.asyncio
    async def test_mock_transport_handles_multiple_nodes(self) -> None:
        """MockUDPTransport should handle multiple registered nodes simultaneously."""
        from unittest.mock import AsyncMock

        from src.mesh.udp_transport import MockUDPTransport

        transport = MockUDPTransport()

        # Register 5 nodes at different addresses
        nodes = {}
        for i in range(5):
            addr = ("::1", 2113 + i)
            mock_node = AsyncMock()
            mock_node.handle_message = AsyncMock(return_value=f"response_{i}".encode())
            transport.register_node(addr, mock_node)
            nodes[addr] = mock_node

        # Send message to each node
        for i, addr in enumerate(nodes.keys()):
            await transport.sendto(f"msg_{i}".encode(), addr)

        # Receive all responses
        responses = []
        for _ in range(5):
            data, addr = await transport.recvfrom()
            responses.append((data, addr))

        # Verify each node received its message
        for i, (_addr, node) in enumerate(nodes.items()):
            node.handle_message.assert_called_once_with(f"msg_{i}".encode())

        # Verify all responses received (order may vary)
        response_data = [data.decode() for data, _ in responses]
        assert len(response_data) == 5
        assert all(f"response_{i}" in response_data for i in range(5))


class TestUDP6RPCWithTransport:
    """Test UDP6RPC integration with mock transport."""

    @pytest.mark.asyncio
    async def test_udp6rpc_with_mock_transport_encodes_cbor(self) -> Any:
        """UDP6RPC with mock transport should encode messages as CBOR."""
        from unittest.mock import AsyncMock

        import cbor2

        from src.mesh.udp6_rpc import UDP6RPC
        from src.mesh.udp_transport import MockUDPTransport

        # Create mock transport
        transport = MockUDPTransport()

        # Create mock node that captures raw data
        captured_data = []
        mock_node = AsyncMock()

        async def capture_message(data: Any) -> Any:
            captured_data.append(data)
            return cbor2.dumps({"status": "ok"})

        mock_node.handle_message = capture_message

        addr = ("::1", 2113)
        transport.register_node(addr, mock_node)

        # Create UDP6RPC with mock transport
        rpc = await UDP6RPC.create_with_mock_transport(transport)

        # Send RPC message (destination_uri format: [host]:port)
        await rpc.send_rpc(f"[{addr[0]}]:{addr[1]}", "register", [{"mac": "AA:BB:CC:DD:EE:FF"}])

        # Verify CBOR encoding happened
        assert len(captured_data) == 1
        decoded = cbor2.loads(captured_data[0])

        # Should be CBOR-encoded list: [function_name, [args]]
        assert isinstance(decoded, list)
        assert decoded[0] == "register"
        assert decoded[1] == [{"mac": "AA:BB:CC:DD:EE:FF"}]


class TestMockUDPTransportMulticast:
    """Test multicast behavior in MockUDPTransport."""

    @pytest.mark.asyncio
    async def test_mock_transport_multicast_broadcasts_to_all_nodes(self) -> None:
        """Sending to ff02::1 should broadcast to all registered nodes."""
        from unittest.mock import AsyncMock

        from src.mesh.udp_transport import MockUDPTransport

        transport = MockUDPTransport()

        # Register 3 nodes
        nodes = []
        for i in range(3):
            addr = ("::1", 2113 + i)
            mock_node = AsyncMock()
            mock_node.handle_message = AsyncMock(return_value=f"resp_{i}".encode())
            transport.register_node(addr, mock_node)
            nodes.append((addr, mock_node))

        # Send to multicast address
        multicast_addr = ("ff03::1", 5683)
        await transport.sendto(b"multicast_msg", multicast_addr)

        # All nodes should have received the message
        for _addr, node in nodes:
            node.handle_message.assert_called_once_with(b"multicast_msg")

        # Should receive 3 responses
        responses = []
        for _ in range(3):
            data, addr = await transport.recvfrom()
            responses.append(data)

        # Verify all responses received
        assert len(responses) == 3
        response_strs = [r.decode() for r in responses]
        assert all(f"resp_{i}" in response_strs for i in range(3))
