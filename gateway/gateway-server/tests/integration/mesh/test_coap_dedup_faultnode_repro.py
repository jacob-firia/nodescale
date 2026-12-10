# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A node that answers one poll then goes silent drives the
real gateway poll path to a real aiocoap ConRetransmitsExceeded, and after
MAX_FAILED_POLLS the node transitions ONLINE -> OFFLINE with observer notify.

This is the 'node-goes-silent-after-working' shape, and it exercises exactly
the gateway-server code path a real `aiocoap.error.ConRetransmitsExceeded`
hits (poll_node's failure
handling, record_failed_poll, the 3-strikes OFFLINE transition, and the
status-change notification).

Exception-routing note (verified against aiocoap==0.4.17 + src/mesh/gateway.py):
`aiocoap.error.ConRetransmitsExceeded` subclasses *aiocoap's* `TimeoutError`
(`aiocoap.error.TimeoutError`), which is NOT the builtin `TimeoutError` — its
MRO is ConRetransmitsExceeded -> aiocoap.error.TimeoutError -> NetworkError ->
Error -> Exception. `poll_node`'s `except TimeoutError:` branch matches the
*builtin* TimeoutError, so it does NOT catch this; the concrete
ConRetransmitsExceeded is instead caught by poll_node's generic
`except Exception` branch. That branch performs the identical
record_failed_poll(max_failed_polls) -> ONLINE->OFFLINE _notify_status_change
work as the TimeoutError branch (it has no OSError errno, so
stuck_transport_errno returns None and no context-reset path fires). The
end-to-end behavior this test asserts is therefore the same either way.

Determinism + speed: the gateway's real CoAPRPC client builds reliable
requests with `transport_tuning=aiocoap.Reliable` (read at call-time in
CoAPRPC.send_rpc). We monkeypatch `aiocoap.Reliable` to a fast TransportTuning
so the retransmit schedule (default MAX_TRANSMIT_SPAN ~45s) collapses to
~0.3s and ConRetransmitsExceeded is raised in a fraction of a second. No
production code is touched. rpc_timeout is set LARGER than that span so the
concrete ConRetransmitsExceeded surfaces from send_rpc rather than a plain
asyncio.TimeoutError from send_rpc_with_timeout's wait_for.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import aiocoap
import aiocoap.error
import pytest
import pytest_asyncio

from src.mesh.coap_rpc import CoAPRPC
from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import DEFAULT_MESH_ID
from src.mesh.node_proxy import TransportNodeProxy
from src.testing.coap_test_harness import FastReliable

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = pytest.mark.integration


def _make_dummy_sync_manager() -> MagicMock:
    sm = MagicMock()
    sm.get_pending_desired_data.return_value = {}
    sm.get_earliest_queue_time.return_value = None
    return sm


@pytest.fixture
def mock_udp_rpc() -> Any:
    udp_rpc = MagicMock()
    udp_rpc.register_handler = MagicMock()
    return udp_rpc


@pytest_asyncio.fixture
async def coap_client() -> AsyncIterator[CoAPRPC]:
    """A real CoAPRPC client context (no server site) for the gateway to poll with."""
    rpc = await CoAPRPC.create_client()
    try:
        yield rpc
    finally:
        await rpc.shutdown()


@pytest.fixture
def gateway(coap_client: CoAPRPC, mock_udp_rpc: Any) -> MeshGateway:
    # rpc_timeout=2.0 is deliberately LARGER than FastReliable's ~0.3s
    # MAX_TRANSMIT_SPAN so the real ConRetransmitsExceeded surfaces from
    # send_rpc before send_rpc_with_timeout's wait_for would fire.
    # max_failed_polls=3 matches production MAX_FAILED_POLLS (the 3-strikes
    # transition this test is about).
    return MeshGateway(
        rpc=coap_client,
        udp_rpc=mock_udp_rpc,
        mesh_config={"rpc_timeout": 2.0, "max_failed_polls": 3},
        sync_manager_factory=lambda _mac, _ref: _make_dummy_sync_manager(),
    )


@pytest.fixture
def node(gateway: MeshGateway, fault_node) -> TransportNodeProxy:
    twin = TransportNodeProxy(
        node_mac="AA:BB:CC:DD:EE:FF",
        node_uri=fault_node.uri,  # coap://[::1]:<port> pointing at the FaultNode
        sync_manager=_make_dummy_sync_manager(),
    )
    twin.status = ConnectionStatus.ONLINE
    gateway.registered_nodes[twin.mac] = twin
    return twin


@pytest.mark.asyncio
async def test_first_poll_succeeds_then_real_con_retransmits_drives_offline(
    monkeypatch: pytest.MonkeyPatch,
    gateway: MeshGateway,
    node: TransportNodeProxy,
    fault_node,
) -> None:
    """success -> real ConRetransmitsExceeded -> OFFLINE + ONLINE->OFFLINE observer."""
    # Shrink the retransmit schedule for the gateway's real client. CoAPRPC
    # reads aiocoap.Reliable at call-time, so patching the module attribute
    # redirects the client without touching production code.
    monkeypatch.setattr(aiocoap, "Reliable", FastReliable)
    # Polls go out on each node's own tuning (send_rpc_with_timeout); point
    # that at FastReliable too so a silent node's attempts exhaust in ~0.3s.
    monkeypatch.setattr(CoAPRPC, "_tuning_for", lambda _self, _uri, _func, *, probe, **_kw: FastReliable())

    transitions: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []

    def record(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        transitions.append((mac, old, new))

    gateway.register_status_change_observer(record)

    fault_node.configure_respond_once_then_hang()

    # Poll #1: FaultNode answers normally -> node stays ONLINE, no failures.
    await gateway.poll_node(node)
    assert node.status == ConnectionStatus.ONLINE, "first poll should have succeeded"
    assert node.failed_polls == 0
    assert transitions == [], "no transition expected on a successful first poll"

    # Deterministically establish message-layer silence before probing again.
    # Poll #1 scheduled FaultNode.go_silent (shut the aiocoap server, bind a
    # silent-drop socket on the same port); wait for it so request #2 cannot
    # race an empty-ACK from the still-up server (which would block
    # ~EXCHANGE_LIFETIME instead of retransmit-exhausting).
    await fault_node.wait_until_silent()

    # Poll #2: FaultNode hangs. Prove the gateway's real aiocoap client raises
    # the CONCRETE ConRetransmitsExceeded (not a mock, not a generic Exception)
    # by calling send_rpc directly against the same URI with the patched tuning.
    with pytest.raises(aiocoap.error.ConRetransmitsExceeded):
        await gateway.rpc.send_rpc(node.uri, "get", [])

    # Polls #2..#N via the gateway poll path: each hung poll exhausts
    # retransmits -> ConRetransmitsExceeded -> poll_node's generic
    # `except Exception` branch -> record_failed_poll. After max_failed_polls
    # (3) consecutive failures the node transitions to OFFLINE. The direct
    # send_rpc above did NOT call poll_node, so the twin's failure counter is
    # still 0 here. Drive exactly max_failed_polls poll cycles.
    max_failed_polls = gateway.sweeps[DEFAULT_MESH_ID].tuning["max_failed_polls"]
    for _ in range(max_failed_polls):
        await gateway.poll_node(node)

    assert node.status == ConnectionStatus.OFFLINE, (
        "node should be OFFLINE after max_failed_polls consecutive " "ConRetransmitsExceeded failures"
    )
    assert transitions == [
        (node.mac, ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)
    ], "observer must see exactly one ONLINE->OFFLINE transition"
