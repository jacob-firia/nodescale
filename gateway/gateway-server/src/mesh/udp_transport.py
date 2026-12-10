# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""
UDP Transport Abstraction Layer

Provides abstract interface for UDP datagram communication and implementations
for both real sockets and in-memory mocking.
"""

import asyncio
from abc import ABC, abstractmethod
from typing import Any


class UDPTransport(ABC):
    """Abstract base class for UDP transport implementations."""

    @abstractmethod
    async def sendto(self, data: bytes, addr: tuple[str, int]) -> None:
        """Send UDP datagram to address.

        Args:
            data: Bytes to send
            addr: Tuple of (host, port)
        """

    @abstractmethod
    async def recvfrom(self) -> tuple[bytes, tuple[str, int]]:
        """Receive UDP datagram.

        Returns:
            Tuple of (data, source_address)
        """

    @abstractmethod
    def close(self) -> None:
        """Close transport and release resources."""


class MockUDPTransport(UDPTransport):
    """In-memory UDP transport for testing.

    Routes messages to registered mock nodes without real network I/O.
    """

    def __init__(self) -> None:
        """Initialize mock transport with empty node registry."""
        self._nodes: dict[tuple[str, int], Any] = {}  # addr -> mock node
        self._queue: asyncio.Queue[tuple[bytes, tuple[str, int]]] = asyncio.Queue()

    def register_node(self, addr: tuple[str, int], node: Any) -> None:
        """Register a mock node at a specific address.

        Args:
            addr: Address tuple (host, port)
            node: Mock node object with handle_message method
        """
        self._nodes[addr] = node

    async def sendto(self, data: bytes, addr: tuple[str, int]) -> None:
        """Send message to registered node or broadcast for multicast.

        Args:
            data: Message bytes
            addr: Destination address
        """
        # Check if this is a multicast address (ff02:: link-local, ff03:: realm-local)
        if addr[0].startswith("ff02::") or addr[0].startswith("ff03::"):
            # Broadcast to all registered nodes
            for node_addr, node in self._nodes.items():
                response = await node.handle_message(data)
                if response:
                    await self._queue.put((response, node_addr))
        else:
            # Unicast to specific node
            node = self._nodes.get(addr)
            if node:
                response = await node.handle_message(data)
                if response:
                    await self._queue.put((response, addr))

    async def recvfrom(self) -> tuple[bytes, tuple[str, int]]:
        """Receive response from queue.

        Returns:
            Tuple of (data, source_address)
        """
        return await self._queue.get()

    def close(self) -> None:
        """Close transport (no-op for mock)."""
