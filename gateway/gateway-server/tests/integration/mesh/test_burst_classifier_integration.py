# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration test: sustained ECONNREFUSED moves a node from newly stuck to awaiting rejoin.

Sets up a real NodeStuckMonitor with a short threshold (threshold=5s)
and a node that raises ECONNREFUSED on every poll. Verifies:
  - The first stuck poll writes a MEDIUM ``errno_econnrefused`` record.
  - After threshold_sec, the record is the LOW ``node_stuck_await_rejoin``.
  - Neither resets the CoAP context.

Uses direct gateway.poll_node calls rather than the full polling loop for
deterministic clock control.
"""

import asyncio
import errno as _errno
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import DEFAULT_MESH_ID
from src.mesh.node_stuck_monitor import NodeStuckMonitor


def _make_econnrefused_exc():
    exc = OSError(_errno.ECONNREFUSED, "Connection refused")
    exc.errno = _errno.ECONNREFUSED
    return exc


def _make_node_twin(mac: str = "AA:BB:CC:DD:EE:FF:00:11"):
    node = MagicMock()
    node.mac = mac
    node.mesh_id = DEFAULT_MESH_ID
    node.uri = "coap://[fd12::1]:5683"
    node.is_detached = True
    node._sync_manager = MagicMock()
    node._sync_manager.get_pending_desired_data.return_value = {}
    node.record_poll_attempt = MagicMock()
    node.record_successful_response = MagicMock(return_value=False)
    node.record_failed_poll = MagicMock(return_value=False)
    node.failed_polls = 0
    node.status = MagicMock()
    return node


@pytest.mark.integration
class TestBurstClassifierSustainedStuck:
    @pytest.mark.asyncio
    async def test_a_node_stuck_past_the_threshold_moves_to_awaiting_rejoin(self):
        """MEDIUM errno record while newly stuck, LOW await-rejoin once past threshold; never a reset."""
        monitor = NodeStuckMonitor(threshold_sec=5)
        rpc = MagicMock()
        rpc.send_rpc_with_timeout = AsyncMock(side_effect=_make_econnrefused_exc())
        gw = MeshGateway(rpc=rpc, udp_rpc=MagicMock(), node_stuck_monitor=monitor)

        node = _make_node_twin()
        gw.registered_nodes[node.mac] = node

        error_store = MagicMock()
        with (
            patch("src.mesh.gateway.stuck_transport_errno", return_value=_errno.ECONNREFUSED),
            patch("src.mesh.gateway.get_error_store", return_value=error_store),
        ):
            with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1000.0):
                await gw.poll_node(node)

            with patch("src.mesh.node_stuck_monitor.duration_since_monotonic", return_value=10.0):
                await gw.poll_node(node)

        pending = gw.cancel_pending_probes()
        if pending:
            await asyncio.wait(pending)

        codes = [c.args[0].error_code for c in error_store.record.call_args_list]
        assert codes == ["errno_econnrefused", "node_stuck_await_rejoin"]
        assert gw.context_reset_count == 0

    @pytest.mark.asyncio
    async def test_successful_poll_clears_stuck_state(self):
        """After a successful poll, stuck state is cleared for the node."""
        monitor = NodeStuckMonitor(threshold_sec=5)
        rpc = MagicMock()

        # First poll fails, second succeeds.
        rpc.send_rpc_with_timeout = AsyncMock(side_effect=[_make_econnrefused_exc(), {"1": {}}])
        gw = MeshGateway(rpc=rpc, udp_rpc=MagicMock(), node_stuck_monitor=monitor)

        node = _make_node_twin()
        node.record_successful_response.return_value = False
        gw.registered_nodes[node.mac] = node

        with (
            patch("src.mesh.gateway.stuck_transport_errno", return_value=_errno.ECONNREFUSED),
            patch("src.mesh.gateway.get_error_store", return_value=None),
            patch("src.mesh.gateway.decode_inbound_partial", return_value=({}, {}, {})),
        ):
            with patch("src.mesh.node_stuck_monitor.monotonic", return_value=1000.0):
                await gw.poll_node(node)  # fail → entry added

            assert monitor.stuck_node_count() == 1

            # Reset the side effect to succeed on second call - already set in side_effect list
            await gw.poll_node(node)  # success → entry cleared

        assert monitor.stuck_node_count() == 0
