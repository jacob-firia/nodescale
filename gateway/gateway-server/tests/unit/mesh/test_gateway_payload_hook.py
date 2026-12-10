# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests: FgetPayloadMonitor hook in MeshGateway.poll_node.

Verifies that:
  1. When _fget_payload_monitor is injected, poll_node calls on_payload_decoded
     with a non-negative byte count after a successful dict response.
  2. When _fget_payload_monitor is absent, poll_node does not raise.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.mesh.mesh_sweep import DEFAULT_MESH_ID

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


def _make_gateway_with_mock_response(response: object):
    """Build a minimal MeshGateway whose RPC returns *response*."""
    from src.mesh.gateway import MeshGateway

    rpc = MagicMock()
    rpc.send_rpc_with_timeout = AsyncMock(return_value=response)
    udp_rpc = MagicMock()
    monitor = MagicMock()
    monitor.on_stuck_errno.return_value = None
    monitor.on_successful_poll = MagicMock()
    gw = MeshGateway(rpc=rpc, udp_rpc=udp_rpc, node_stuck_monitor=monitor)
    return gw


@pytest.mark.asyncio
async def test_poll_node_calls_fget_monitor_when_injected():
    """When _fget_payload_monitor is injected, poll_node calls on_payload_decoded
    with a non-negative byte count after a successful dict response."""
    # Minimal dict response that decode_inbound_partial will accept.
    fake_response = {1: {1: "1.0"}}  # node feature-set key=1 with fw version

    gw = _make_gateway_with_mock_response(fake_response)
    node = _make_node_twin()
    gw.registered_nodes[node.mac] = node

    mock_monitor = MagicMock()
    gw._fget_payload_monitor = mock_monitor

    with (
        patch("src.mesh.gateway.decode_inbound_partial", return_value=({}, {}, {})),
        patch("src.mesh.gateway.get_error_store", return_value=None),
        patch.object(gw, "_notify_update_observers"),
        patch.object(gw, "_prior_feature_data", return_value=None),
        patch.object(gw, "_notify_status_change"),
    ):
        await gw.poll_node(node)

    mock_monitor.on_payload_decoded.assert_called_once()
    args = mock_monitor.on_payload_decoded.call_args[0]
    assert len(args) == 2
    assert isinstance(args[1], int)
    assert args[1] >= 0


@pytest.mark.asyncio
async def test_poll_node_safe_without_fget_monitor():
    """When _fget_payload_monitor is NOT injected, poll_node must not raise."""
    fake_response = {1: {1: "1.0"}}

    gw = _make_gateway_with_mock_response(fake_response)
    node = _make_node_twin()
    gw.registered_nodes[node.mac] = node

    # Ensure the attribute is absent.
    if hasattr(gw, "_fget_payload_monitor"):
        delattr(gw, "_fget_payload_monitor")

    with (
        patch("src.mesh.gateway.decode_inbound_partial", return_value=({}, {}, {})),
        patch("src.mesh.gateway.get_error_store", return_value=None),
        patch.object(gw, "_notify_update_observers"),
        patch.object(gw, "_prior_feature_data", return_value=None),
        patch.object(gw, "_notify_status_change"),
    ):
        # Must not raise.
        await gw.poll_node(node)
