# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Real-aiocoap NetworkError handling in send_command."""

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.core.devices.exceptions import MeshTransportError
from src.mesh.coap_rpc import WISUN_TIMING
from src.mesh.service import MeshService


@pytest.mark.integration
@pytest.mark.asyncio
async def test_send_command_against_unreachable_node_yields_transport_error(
    coap_rpc_client,
):
    """A bad URI (no listener) yields a real NetworkError that send_command
    translates to MeshTransportError."""
    service = MeshService()
    service._rpc = coap_rpc_client
    service._gateway = MagicMock()
    node = MagicMock()
    node.uri = "coap://[::1]:1"  # port 1 — guaranteed nothing listening
    node.online = True
    node.mesh_id = "subghz"
    service._gateway.registered_nodes = {"node-1": node}
    service._gateway.sweeps = {"subghz": SimpleNamespace(timing=WISUN_TIMING)}

    with pytest.raises(MeshTransportError):
        # Ensure a short timeout so the test doesn't drag
        async with asyncio.timeout(3.0):
            await service.send_command("node-1", "version")
