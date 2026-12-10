# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration test: two concurrent polls to the SAME node must be serialized
*by the gateway*, so the second poll's timeout budget measures the node — not
time spent queued behind the first poll.

The collision is structural: the regular cycle (``poll_all_once``,
gateway.py ~1184) and the expedited loop (``_expedited_poll_loop``,
gateway.py ~1248) both call ``poll_node`` on the same ``TransportNodeProxy``,
and the only shared guard is the *global* ``poll_semaphore`` (capacity 10) —
nothing per-node. At the transport, aiocoap's NSTART=1 queues the second
request client-side per peer; but ``send_rpc_with_timeout`` starts the second
poll's ``wait_for`` clock the moment ``poll_node`` calls it, so the second
request burns its entire ``rpc_timeout`` budget waiting for the first
exchange's slot. Consequence: one slow event on a node makes the *trailing*
concurrent poll fail spuriously — a ``failed_polls`` strike for a request that
spent ~100% of its budget in a queue — compressing the 3-strikes OFFLINE
proxy by counting one real event twice.

The scenario (deterministic, via FaultNode's respond_on_signal — no sleeps on
the success path):

1. Poll A reaches the node and is held open (the "slow request").
2. Poll B is launched concurrently at the same node.
3. A times out — a *real* failure (its request reached the node).
4. The node recovers (release) shortly after A's failure.
5. CORRECT behavior: B — serialized *behind* A by the gateway, with its own
   full timeout budget starting after A finished — reaches the recovered node
   and SUCCEEDS. The node ends with one real failure and one success
   (``failed_polls`` reset by the success), not two failures.

Per-node CoAP serialization. Runs on darwin too: nothing here rebinds ports or binds
``::``.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
import pytest_asyncio

from src.mesh.coap_rpc import CoAPRPC
from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway
from src.mesh.node_proxy import TransportNodeProxy
from src.testing.coap_test_harness import assert_nstart_freed

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = pytest.mark.integration

RPC_TIMEOUT = 1.0  # short so a held-open request times out quickly


def _make_dummy_sync_manager() -> MagicMock:
    sm = MagicMock()
    sm.get_pending_desired_data.return_value = {}
    sm.get_earliest_queue_time.return_value = None
    return sm


@pytest_asyncio.fixture
async def coap_client() -> AsyncIterator[CoAPRPC]:
    """A real CoAPRPC client context (no server site) for the gateway to poll with."""
    rpc = await CoAPRPC.create_client()
    try:
        yield rpc
    finally:
        await rpc.shutdown()


@pytest.fixture
def gateway(coap_client: CoAPRPC) -> MeshGateway:
    # max_failed_polls=99: keep the node ONLINE through the engineered failure
    # so the assertions read the failure counters directly instead of status
    # transitions.
    return MeshGateway(
        rpc=coap_client,
        udp_rpc=MagicMock(register_handler=MagicMock()),
        mesh_config={"rpc_timeout": RPC_TIMEOUT, "max_failed_polls": 99},
        sync_manager_factory=lambda _mac, _ref: _make_dummy_sync_manager(),
    )


@pytest.fixture
def node(gateway: MeshGateway, fault_node) -> TransportNodeProxy:
    twin = TransportNodeProxy(
        node_mac="AA:BB:CC:DD:EE:FF",
        node_uri=fault_node.uri,
        sync_manager=_make_dummy_sync_manager(),
    )
    twin.status = ConnectionStatus.ONLINE
    gateway.registered_nodes[twin.mac] = twin
    return twin


@pytest.mark.asyncio
async def test_same_node_serialization_second_poll_gets_full_timeout_budget(
    gateway: MeshGateway,
    node: TransportNodeProxy,
    fault_node,
) -> None:
    """One slow event on a node must cost ONE failed poll, not two.

    Poll A is held open at the node and times out (real failure). Poll B ran
    concurrently against the same node; the node recovers right after A's
    failure. B must succeed: it is serialized behind A *by the gateway*, so its
    ``rpc_timeout`` starts when its request can actually go on the wire —
    without that, B's budget is consumed queued behind A's NSTART slot and B
    fails spuriously (the pre-fix behavior: response_count==0, failed_polls==2).
    """
    fault_node.configure_respond_on_signal()

    # Poll A reaches the node and is parked there (the slow request).
    a_task = asyncio.create_task(gateway.poll_node(node))
    await fault_node.wait_until_blocked()
    assert fault_node.signal_handler_entries == 1

    # Poll B: concurrent poll at the SAME node (the poll_all_once x expedited shape).
    b_task = asyncio.create_task(gateway.poll_node(node))

    # A times out — a real failure; its request genuinely reached the node.
    await a_task

    # The node recovers shortly after the slow event. The margin (0.2s) is
    # well inside B's full budget (1.0s) but after the moment pre-fix B has
    # already burned its budget in the queue.
    await asyncio.sleep(0.2)
    fault_node.release()
    await b_task

    # The recovered node answered B over its own, full timeout budget.
    assert fault_node.signal_handler_entries == 2, "poll B's request never reached the node"
    assert node.response_count == 1, (
        "poll B must SUCCEED against the recovered node — if it failed, its "
        "timeout budget was consumed queued behind poll A (self-collision)"
    )
    assert node.failed_polls == 0, (
        "one slow event must cost one failed poll (A), reset by B's success — "
        "failed_polls==2 means the single event was double-counted"
    )
    assert node.status == ConnectionStatus.ONLINE

    # And the NSTART slot is healthy afterwards.
    await assert_nstart_freed(gateway.rpc, node.uri)
