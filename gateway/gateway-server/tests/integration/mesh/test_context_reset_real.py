# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration test: a dead-reader trigger fires a REAL context reset, and
polling recovers over the genuinely rebuilt aiocoap context.

Why this exists: the mock bus's ``restart_context`` is a no-op
(src/simulation/mock/mesh_bus.py), so the e2e tier proves only the reset's
bookkeeping. This test closes that gap at the real-aiocoap tier: real
``MeshGateway`` + real ``CoAPRPC`` client + real ``FaultNode`` servers. An
all-silent fleet first proves that silence alone resets nothing; then the
receive-queue watchdog sees a stalled queue and fires the reset through the
REAL ``CoAPRPC.restart_context()``. The load-bearing assertion is context
*identity*: the post-reset successes arrive over a context object that is NOT
the pre-reset one.

Honest scope:
green here proves "the reset mechanism rebuilds a working transport context" —
the cure for a gateway-side aiocoap wedge. It does NOT prove that a context
reset is why a production fleet recovered; external causes (e.g. a wsbrd PAN
re-form) heal by nodes rejoining the mesh, independent of our context.

Linux-only: ``restart_context`` rebinds to ``("::", listen_port)`` (the
production dual-stack bind), which aiocoap rejects on macOS — the same gate as
test_restart_context_preserves_wrapper_identity.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import aiocoap
import pytest
import pytest_asyncio

from src.mesh.coap_rpc import CoAPRPC
from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import DEFAULT_MESH_ID
from src.mesh.node_proxy import TransportNodeProxy
from src.testing.coap_test_harness import FastReliable, requires_linux_dual_stack

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = pytest.mark.integration

FLEET_SIZE = 2
SILENT_CYCLES = 3
STALLED_QUEUE_BYTES = 20_000  # above the watchdog's 16 KB threshold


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
    """Real gateway wired for fast silent cycles.

    - rpc_timeout=2.0 is deliberately LARGER than FastReliable's ~0.3s
      MAX_TRANSMIT_SPAN so the concrete ConRetransmitsExceeded surfaces from
      send_rpc (same trick as test_coap_dedup_faultnode_repro.py).
    - max_failed_polls=99 keeps the silent nodes ONLINE so every cycle polls
      the whole fleet.
    """
    udp_rpc = MagicMock()
    udp_rpc.register_handler = MagicMock()
    return MeshGateway(
        rpc=coap_client,
        udp_rpc=udp_rpc,
        mesh_config={
            "rpc_timeout": 2.0,
            "max_failed_polls": 99,
        },
        sync_manager_factory=lambda _mac, _ref: _make_dummy_sync_manager(),
    )


@pytest.mark.asyncio
@requires_linux_dual_stack
async def test_a_dead_reader_reset_rebuilds_the_real_context_and_polling_recovers(
    monkeypatch: pytest.MonkeyPatch,
    gateway: MeshGateway,
    fault_node_factory: Any,
) -> None:
    """Silence resets nothing; a stalled queue → real restart_context → recovery over the REBUILT context."""
    # Shrink the retransmit schedule for the gateway's real client (read at
    # call-time in CoAPRPC.send_rpc; no production code touched).
    monkeypatch.setattr(aiocoap, "Reliable", FastReliable)
    # Polls go out on each node's own tuning (send_rpc_with_timeout); point
    # that at FastReliable too so a silent node's attempts exhaust in ~0.3s.
    monkeypatch.setattr(CoAPRPC, "_tuning_for", lambda _self, _uri, _func, *, probe, **_kw: FastReliable())

    # ── Arrange: a fleet of real FaultNodes, registered ONLINE ─────────────
    fault_nodes = [await fault_node_factory() for _ in range(FLEET_SIZE)]
    twins: list[TransportNodeProxy] = []
    for i, fn in enumerate(fault_nodes):
        twin = TransportNodeProxy(
            node_mac=f"AA:BB:CC:DD:EE:{i:02X}",
            node_uri=fn.uri,
            sync_manager=_make_dummy_sync_manager(),
        )
        twin.status = ConnectionStatus.ONLINE
        gateway.registered_nodes[twin.mac] = twin
        twins.append(twin)

    # Baseline cycle: everyone answers; no stall recorded.
    await gateway.poll_all_once()
    assert gateway.sweeps[DEFAULT_MESH_ID].consecutive_all_timeout_cycles == 0, "baseline cycle must count as a success"
    assert all(t.status == ConnectionStatus.ONLINE for t in twins)

    # ── Act 1: the whole fleet goes silent (deterministic, message-layer) ──
    for fn in fault_nodes:
        await fn.go_silent()

    for _ in range(SILENT_CYCLES):
        await gateway.poll_all_once()
    assert gateway.sweeps[DEFAULT_MESH_ID].consecutive_all_timeout_cycles == SILENT_CYCLES
    assert gateway.context_reset_count == 0, "a silent mesh alone must not reset the context"

    # ── Act 2: the receive-queue watchdog sees a stalled queue twice ───────
    # Capture the inner context identity first — the one observable a no-op
    # restart_context (the mock's) can never change.
    pre_context = gateway.rpc._context
    assert pre_context is not None
    await gateway._recvq_watchdog_check_once(STALLED_QUEUE_BYTES)
    await gateway._recvq_watchdog_check_once(STALLED_QUEUE_BYTES)

    assert gateway._context_reset_trigger == "recvq_stall"
    assert gateway.context_reset_count == 1, "real reset must have completed (it only increments on success)"
    assert gateway.rpc._context is not None, "reset must leave a live context"
    assert gateway.rpc._context is not pre_context, (
        "restart_context must REPLACE the inner aiocoap context — "
        "if the old object is still installed, the 'reset' was a no-op"
    )

    # ── Act 3: fleet comes back; successes travel over the rebuilt context ─
    for fn in fault_nodes:
        await fn.resume()
    pre_responses = {t.mac: t.response_count for t in twins}
    await gateway.poll_all_once()

    # ── Assert: every node answered THROUGH the rebuilt context ────────────
    for t in twins:
        assert t.response_count > pre_responses[t.mac], f"{t.mac} did not answer over the rebuilt context"
    assert gateway.sweeps[DEFAULT_MESH_ID].consecutive_all_timeout_cycles == 0
    assert all(t.status == ConnectionStatus.ONLINE for t in twins)
