# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Real-aiocoap tests for send_rpc_with_timeout race-window translation.

The helper owns the create_task / wait_for / cancel-on-timeout dance and
translates the ``_context = None`` race window during ``restart_context``
into ``MeshTransportTransientError``. These tests pin both behaviours
against a real aiocoap server to catch regressions in either arm.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from src.core.devices.exceptions import MeshTransportTransientError
from src.mesh.coap_rpc import WISUN_TIMING
from src.testing.coap_test_harness import assert_nstart_freed

if TYPE_CHECKING:
    from src.mesh.coap_rpc import CoAPRPC


@pytest.mark.integration
@pytest.mark.asyncio
async def test_send_rpc_with_timeout_translates_runtime_error_to_transient(
    coap_rpc_client: CoAPRPC,
    fault_node,
) -> None:
    """If ``_context`` becomes ``None`` mid-call, the helper raises
    ``MeshTransportTransientError`` (not the bare ``RuntimeError`` from
    ``send_rpc``'s guard clause).
    """
    target_uri = fault_node.uri

    # Force the client into the "context shut down" state that
    # ``CoAPRPC.restart_context()`` opens for a single tick.
    coap_rpc_client._context = None

    with pytest.raises(MeshTransportTransientError):
        await coap_rpc_client.send_rpc_with_timeout(target_uri, "anything", [], timeout=2.0, timing=WISUN_TIMING)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_send_rpc_with_timeout_drains_task_on_timeout(
    coap_rpc_client: CoAPRPC,
    fault_node,
) -> None:
    """On timeout the helper cancels and drains the inner task so the
    NSTART=1 slot is freed before the exception propagates.
    """
    fault_node.configure_hang_forever()
    target_uri = fault_node.uri

    with pytest.raises(TimeoutError):
        await coap_rpc_client.send_rpc_with_timeout(target_uri, "anything", [], timeout=0.5, timing=WISUN_TIMING)

    # Now switch the node back to normal and confirm the NSTART slot is
    # actually free — a leaked slot would queue this fresh request behind
    # the cancelled one and assert_nstart_freed would raise.
    fault_node.configure_respond_with_delay(0)
    await assert_nstart_freed(coap_rpc_client, target_uri, timeout=2.0)
