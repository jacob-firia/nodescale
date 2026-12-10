# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A FaultNode whose port was taken after it was probed starts on a new one.

Test jobs share a host, so a port probed free can be bound by another job
before the node binds it. The node must then move, not error the test.
"""

import socket

import aiocoap
import pytest

from src.testing.coap_test_harness import pick_free_port, start_fault_node


@pytest.mark.integration
@pytest.mark.asyncio
async def test_a_taken_port_moves_the_node_to_a_free_one() -> None:
    port = pick_free_port()
    squatter = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    squatter.bind(("::1", port))
    node = None
    try:
        node = await start_fault_node(port)
        assert not node.uri.endswith(f"]:{port}")
        node.configure_respond_with(aiocoap.CONTENT, b"ok")
        client = await aiocoap.Context.create_client_context()
        try:
            request = aiocoap.Message(code=aiocoap.GET, uri=f"{node.uri}/rpc")
            response = await client.request(request).response
        finally:
            await client.shutdown()
        assert response.payload == b"ok"
    finally:
        squatter.close()
        if node is not None and node._context is not None:
            await node._context.shutdown()
