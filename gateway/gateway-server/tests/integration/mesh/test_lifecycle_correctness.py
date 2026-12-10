# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Real-aiocoap port-release tests for MeshService.stop."""

import socket

import pytest

from src.mesh.coap_rpc import CoAPRPC
from src.testing.coap_test_harness import requires_linux_so_reuseport


@pytest.mark.integration
@pytest.mark.asyncio
@requires_linux_so_reuseport
async def test_coap_rpc_shutdown_releases_port_immediately(free_port: int):
    rpc = await CoAPRPC.create_server(bind=("::1", free_port))
    await rpc.shutdown()

    # Should bind immediately on the same port without EADDRINUSE
    s = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    try:
        s.bind(("::1", free_port))
    finally:
        s.close()
