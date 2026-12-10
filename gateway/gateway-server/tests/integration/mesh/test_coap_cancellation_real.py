# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Real-aiocoap cancellation tests for CoAPRPC._cancel_request."""

import asyncio

import pytest

from src.mesh.coap_rpc import CoAPRPC
from src.testing.coap_test_harness import assert_nstart_freed


@pytest.mark.integration
@pytest.mark.asyncio
async def test_real_aiocoap_send_rpc_timeout_drains_task_and_frees_nstart(fault_node, coap_rpc_client: CoAPRPC) -> None:
    """A timed-out send_rpc must release its NSTART slot for the same remote.

    Without proper cleanup, the next request to the same uri queues
    behind the orphaned exchange and never completes.
    """
    fault_node.configure_hang_forever()
    target_uri = fault_node.uri

    rpc_task = asyncio.create_task(coap_rpc_client.send_rpc(target_uri, "anything", []))

    with pytest.raises(TimeoutError):
        await asyncio.wait_for(rpc_task, timeout=0.5)

    # Reconfigure the node to respond, then verify NSTART is free
    fault_node.configure_respond_with_delay(0)  # immediate response
    await assert_nstart_freed(coap_rpc_client, target_uri, timeout=2.0)
