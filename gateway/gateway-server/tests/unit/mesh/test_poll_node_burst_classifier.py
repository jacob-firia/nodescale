# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests: what MeshGateway.poll_node records for a node's stuck-transport errno.

A stuck errno is node-scope: the node is recorded as newly stuck (MEDIUM
``errno_<sym>``) or, once past the monitor's threshold, as awaiting its rejoin
(LOW ``node_stuck_await_rejoin``). Neither resets the CoAP context.
"""

import asyncio
import errno as _errno
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.mesh.mesh_sweep import DEFAULT_MESH_ID
from src.mesh.node_stuck_monitor import NodeStuckMonitor

pytestmark = pytest.mark.unit


def _make_node_twin(mac: str = "AA:BB:CC:DD:EE:FF:00:11"):
    twin = MagicMock()
    twin.mac = mac
    twin.mesh_id = DEFAULT_MESH_ID
    twin.uri = "coap://[fd12::1]:5683"
    twin.is_detached = True
    twin._sync_manager = MagicMock()
    twin._sync_manager.get_pending_desired_data.return_value = {}
    twin.record_poll_attempt = MagicMock()
    twin.record_successful_response = MagicMock(return_value=False)
    twin.record_failed_poll = MagicMock(return_value=False)
    twin.failed_polls = 0
    twin.status = MagicMock()
    return twin


def _make_gateway(monitor: MagicMock):
    from src.mesh.gateway import MeshGateway

    rpc = MagicMock()
    rpc.send_rpc_with_timeout = AsyncMock(side_effect=OSError("ECONNREFUSED"))
    return MeshGateway(rpc=rpc, udp_rpc=MagicMock(), node_stuck_monitor=monitor)


async def _poll_stuck(gw, node) -> list[str]:
    store = MagicMock()
    with (
        patch("src.mesh.gateway.stuck_transport_errno", return_value=_errno.ECONNREFUSED),
        patch("src.mesh.gateway.get_error_store", return_value=store),
    ):
        await gw.poll_node(node)
    pending = gw.cancel_pending_probes()
    if pending:
        await asyncio.wait(pending)
    return [c.args[0].error_code for c in store.record.call_args_list]


@pytest.mark.asyncio
async def test_a_newly_stuck_node_is_recorded_as_a_transport_error():
    monitor = MagicMock(spec=NodeStuckMonitor)
    monitor.on_stuck_errno.return_value = False
    gw = _make_gateway(monitor)
    node = _make_node_twin()
    gw.registered_nodes[node.mac] = node

    codes = await _poll_stuck(gw, node)

    assert "errno_econnrefused" in codes
    assert gw.context_reset_count == 0
    assert gw._context_reset_trigger == ""


@pytest.mark.asyncio
async def test_a_node_stuck_past_the_threshold_is_awaiting_rejoin():
    monitor = MagicMock(spec=NodeStuckMonitor)
    monitor.on_stuck_errno.return_value = True
    monitor.stuck_duration.return_value = 65.0
    gw = _make_gateway(monitor)
    node = _make_node_twin()
    gw.registered_nodes[node.mac] = node

    codes = await _poll_stuck(gw, node)

    assert "node_stuck_await_rejoin" in codes
    assert "errno_econnrefused" not in codes
    assert gw.context_reset_count == 0


@pytest.mark.asyncio
async def test_a_broken_monitor_is_recorded_as_newly_stuck():
    monitor = MagicMock(spec=NodeStuckMonitor)
    monitor.on_stuck_errno.side_effect = RuntimeError("classifier exploded")
    gw = _make_gateway(monitor)
    node = _make_node_twin()
    gw.registered_nodes[node.mac] = node

    codes = await _poll_stuck(gw, node)

    assert "errno_econnrefused" in codes
    assert gw.context_reset_count == 0


@pytest.mark.asyncio
async def test_successful_poll_calls_on_successful_poll():
    """Successful poll invokes monitor.on_successful_poll."""
    from src.mesh.gateway import MeshGateway

    rpc = MagicMock()
    rpc.send_rpc_with_timeout = AsyncMock(return_value={"1": {}})  # valid response
    udp_rpc = MagicMock()

    monitor = MagicMock(spec=NodeStuckMonitor)
    gw = MeshGateway(rpc=rpc, udp_rpc=udp_rpc, node_stuck_monitor=monitor)

    node = _make_node_twin()
    node.record_successful_response.return_value = False
    gw.registered_nodes[node.mac] = node

    with patch("src.mesh.gateway.decode_inbound_partial", return_value=({}, {}, {})):
        await gw.poll_node(node)

    monitor.on_successful_poll.assert_called_once_with(node.mac)
