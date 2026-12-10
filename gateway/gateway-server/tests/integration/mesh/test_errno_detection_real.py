# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Real-aiocoap errno-detection tests.

The existing test_errno_111_sets_trigger injects bare OSError; this
file uses the FaultNode harness to produce real kernel-→aiocoap
NetworkError wrapping that the substring match never caught in
production.
"""

import errno

import aiocoap.error
import pytest

from src.mesh.transport_errors import stuck_transport_errno


@pytest.mark.integration
@pytest.mark.asyncio
async def test_real_econnrefused_detected_via_cause_chain(fault_node, coap_rpc_client) -> None:
    """A real kernel ECONNREFUSED arrives wrapped in NetworkError; helper detects it."""
    target_uri = fault_node.uri
    await fault_node.simulate_econnrefused()

    with pytest.raises(aiocoap.error.NetworkError) as exc_info:
        await coap_rpc_client.send_rpc(target_uri, "anything", [])

    assert stuck_transport_errno(exc_info.value) == errno.ECONNREFUSED
