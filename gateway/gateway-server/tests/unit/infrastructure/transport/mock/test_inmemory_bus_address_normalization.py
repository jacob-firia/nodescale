# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Test InMemoryMeshBus address normalization."""

from collections.abc import Generator
from typing import Any

import pytest

from src.simulation.mock.mesh_bus import InMemoryMeshBus, MockCoAPRPC


@pytest.fixture(autouse=True)
def reset_bus() -> Generator[Any, None, None]:
    """Reset the singleton bus before each test."""
    InMemoryMeshBus.reset()
    yield
    InMemoryMeshBus.reset()


class TestAddressNormalization:
    """Tests for IPv4/IPv6 loopback address normalization."""

    def test_normalize_ipv4_loopback_to_ipv6(self) -> None:
        """127.0.0.1 should normalize to ::1."""
        bus = InMemoryMeshBus.get_instance()
        result = bus._normalize_addr(("127.0.0.1", 5700))
        assert result == ("::1", 5700)

    def test_normalize_localhost_to_ipv6(self) -> None:
        """localhost should normalize to ::1."""
        bus = InMemoryMeshBus.get_instance()
        result = bus._normalize_addr(("localhost", 5700))
        assert result == ("::1", 5700)

    def test_normalize_ipv6_loopback_unchanged(self) -> None:
        """::1 should remain ::1."""
        bus = InMemoryMeshBus.get_instance()
        result = bus._normalize_addr(("::1", 5700))
        assert result == ("::1", 5700)

    def test_normalize_wildcard_to_ipv6_loopback(self) -> None:
        """:: should normalize to ::1."""
        bus = InMemoryMeshBus.get_instance()
        result = bus._normalize_addr(("::", 5700))
        assert result == ("::1", 5700)

    def test_normalize_removes_brackets(self) -> None:
        """[::1] should normalize to ::1."""
        bus = InMemoryMeshBus.get_instance()
        result = bus._normalize_addr(("[::1]", 5700))
        assert result == ("::1", 5700)

    def test_normalize_strips_interface(self) -> None:
        """fe80::1%lo0 should normalize to fe80::1."""
        bus = InMemoryMeshBus.get_instance()
        result = bus._normalize_addr(("fe80::1%lo0", 5700))
        assert result == ("fe80::1", 5700)


class TestCoAPEndpointLookupWithNormalization:
    """Tests that CoAP lookup works across IPv4/IPv6 registration."""

    @pytest.mark.asyncio
    async def test_register_ipv4_lookup_ipv6(self) -> None:
        """Register with 127.0.0.1, lookup with ::1 should find endpoint."""
        bus = InMemoryMeshBus.get_instance()

        # Register with IPv4 loopback
        coap_rpc = await MockCoAPRPC.create_server(bind=("127.0.0.1", 5700))

        # Lookup with IPv6 loopback
        found = bus.get_coap_endpoint("::1", 5700)
        assert found is coap_rpc

    @pytest.mark.asyncio
    async def test_register_ipv6_lookup_ipv4(self) -> None:
        """Register with ::1, lookup with 127.0.0.1 should find endpoint."""
        bus = InMemoryMeshBus.get_instance()

        # Register with IPv6 loopback
        coap_rpc = await MockCoAPRPC.create_server(bind=("::1", 5700))

        # Lookup with IPv4 loopback
        found = bus.get_coap_endpoint("127.0.0.1", 5700)
        assert found is coap_rpc

    @pytest.mark.asyncio
    async def test_multiple_ports_distinguished(self) -> None:
        """Multiple endpoints on different ports should be distinguishable."""
        bus = InMemoryMeshBus.get_instance()

        coap_5700 = await MockCoAPRPC.create_server(bind=("127.0.0.1", 5700))
        coap_5701 = await MockCoAPRPC.create_server(bind=("127.0.0.1", 5701))

        # Lookup with IPv6 should find correct endpoint by port
        assert bus.get_coap_endpoint("::1", 5700) is coap_5700
        assert bus.get_coap_endpoint("::1", 5701) is coap_5701
