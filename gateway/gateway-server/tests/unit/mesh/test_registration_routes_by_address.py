# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pin the routing invariant.

The gateway must poll every node at exactly the ``address:5683`` it registered
from — the CoAP port is **never** guessed from the node name. A name→port guess
(``tst_node-N`` → ``5700+(N-1)``) polls a fleet with other names at the wrong
port, and a fleet swap aliases stale proxies onto reused ports.

These tests encode the routing invariant (always 5683, address from the
registration). Every node — including ``tst_node-*`` — resolves to ``:5683``
by the address it registered from. They deliberately do **not** rely on any
dev-only port injection, which would hide a wrong port in the e2e harness.

"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.devices.use_cases.property_sync_manager import CommandsManager
from src.mesh.gateway import MeshGateway

pytestmark = pytest.mark.unit

# The single CoAP port every real node answers on; the mock must match it.
DEFAULT_COAP_PORT = 5683


@pytest.fixture
def gateway() -> MeshGateway:
    """MeshGateway with mocked transports and a real sync-manager factory.

    Mirrors the construction in test_registration_observer.py.
    """
    rpc: Any = MagicMock()
    rpc.send_rpc = AsyncMock()
    rpc.send_rpc_with_timeout = AsyncMock()
    udp_rpc: Any = MagicMock()
    udp_rpc.register_handler = MagicMock()
    commands_manager = CommandsManager()
    return MeshGateway(
        rpc=rpc,
        udp_rpc=udp_rpc,
        mesh_config={"rpc_timeout": 1.0, "advertisement_interval": 10},
        sync_manager_factory=commands_manager.create_mesh_sync_manager,
    )


async def _register_uri(gateway: MeshGateway, addr: str, node_mac: str) -> str:
    """Register ``node_mac`` from ``addr`` and return the proxy's poll URI."""
    await gateway.handle_registration((addr, 9999), [node_mac])
    return gateway.registered_nodes[node_mac].uri


class TestPollPortIsAlwaysDefault:
    """The poll target must be ``[registration-address]:5683`` for EVERY node,
    regardless of the node's name — the port is never name-derived."""

    @pytest.mark.asyncio
    async def test_non_tst_node_routes_to_5683(self, gateway: MeshGateway) -> None:
        # env-a already hits the address-based ``else`` branch today — documents
        # the asymmetry that the tst_node case below violates.
        uri = await _register_uri(gateway, "fd00:0::5", "env-a")
        assert uri == f"coap://[fd00:0::5]:{DEFAULT_COAP_PORT}"

    @pytest.mark.asyncio
    async def test_tst_node_also_routes_to_5683(self, gateway: MeshGateway) -> None:
        # A tst_node-* name implies no port: it registers from
        # fd00:0::1 and is polled at :5683, exactly like any other node.
        uri = await _register_uri(gateway, "fd00:0::1", "tst_node-1")
        assert uri == f"coap://[fd00:0::1]:{DEFAULT_COAP_PORT}"

    @pytest.mark.asyncio
    async def test_port_is_independent_of_name(self, gateway: MeshGateway) -> None:
        # Two differently-named nodes, two distinct addresses: both resolve to
        # the SAME port (5683), proving the port doesn't come from the name.
        tst_uri = await _register_uri(gateway, "fd00:0::7", "tst_node-7")
        env_uri = await _register_uri(gateway, "fd00:0::8", "env-c")
        assert tst_uri.endswith(f":{DEFAULT_COAP_PORT}")
        assert env_uri.endswith(f":{DEFAULT_COAP_PORT}")


def test_gateway_has_no_name_to_port_crutch(gateway: MeshGateway) -> None:
    """Guard: the gateway has no dev-only ``test_node_ports`` seam.

    Routing is purely by registration address; a MAC→port map (or the
    ``tst_node-N`` name guess) would bring the fleet-swap aliasing — so assert
    the attribute does not exist.
    """
    assert not hasattr(gateway, "test_node_ports")
