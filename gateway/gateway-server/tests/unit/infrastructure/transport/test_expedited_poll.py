# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the dedicated expedited poll loop.

Tests verify that user-initiated property changes trigger an immediate poll
via the _expedited_poll_loop, without waiting for the main poll cycle.
"""

import asyncio
import contextlib
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.devices.use_cases.property_sync_manager import PropertySyncManager, SyncStatus
from src.mesh.feature_data import ConnectionStatus
from src.mesh.features_desc import NODE_SET
from src.mesh.gateway import MeshGateway
from src.mesh.node_proxy import TransportNodeProxy


def _make_dummy_sync_manager() -> MagicMock:
    """MagicMock with serializable defaults so CBOR encoding in observability decorators doesn't explode."""
    sm = MagicMock()
    sm.get_pending_desired_data.return_value = {}
    sm.get_earliest_queue_time.return_value = None
    return sm


def _dummy_sync_manager_factory(_mac: str, _node_status_ref: Any) -> MagicMock:
    return _make_dummy_sync_manager()


@pytest.fixture
def mock_rpc() -> Any:
    """Create a mock RPC that can be configured per-test."""
    rpc = MagicMock()
    rpc.send_rpc = AsyncMock()

    async def _swt(uri, func, args, *, timeout, response_expected=True, probe=False, timing=None):
        # Shim mirrors CoAPRPC.send_rpc_with_timeout: tests configure
        # side_effect/return_value on rpc.send_rpc and the helper delegates
        # here. The timeout is honoured so hangs surface as TimeoutError
        # under the same wall-clock contract as the real helper.
        return await asyncio.wait_for(
            rpc.send_rpc(uri, func, args, response_expected=response_expected),
            timeout=timeout,
        )

    rpc.send_rpc_with_timeout = AsyncMock(side_effect=_swt)
    return rpc


@pytest.fixture
def mock_udp_rpc() -> Any:
    """Create a mock UDP RPC."""
    udp_rpc = MagicMock()
    udp_rpc.register_handler = MagicMock()
    return udp_rpc


@pytest.fixture
def gateway(mock_rpc: Any, mock_udp_rpc: Any) -> Any:
    """Create a MeshGateway with mocked RPC."""
    return MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        sync_manager_factory=_dummy_sync_manager_factory,
        mesh_config={
            "rpc_timeout": 1.0,
            "max_failed_polls": 3,
        },
    )


@pytest.fixture
def node_twin() -> Any:
    """Create a TransportNodeProxy for testing.

    Uses a real PropertySyncManager so tests that exercise set_desired_property
    and get_property_sync_state observe genuine sync state transitions.
    """
    twin = TransportNodeProxy(
        node_mac="AA:BB:CC:DD:EE:FF",
        node_uri="coap://[fe80::1]:5683",
        sync_manager=PropertySyncManager("AA:BB:CC:DD:EE:FF"),
    )
    twin.status = ConnectionStatus.ONLINE
    return twin


async def _run_expedited_loop_briefly(gateway: Any, duration: Any = 0.15) -> None:
    """Start the expedited loop, let it process, then cancel."""
    task = asyncio.create_task(gateway._expedited_poll_loop())
    await asyncio.sleep(duration)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


@pytest.mark.unit
class TestRequestExpeditedPoll:
    """Tests for the synchronous request_expedited_poll method."""

    def test_sets_event_and_adds_to_pending(self, gateway: Any, node_twin: Any) -> None:
        """request_expedited_poll should add MAC to pending set and set event."""
        gateway.registered_nodes[node_twin.mac] = node_twin

        result = gateway.request_expedited_poll(node_twin.mac)

        assert result is True
        assert node_twin.mac in gateway._expedited_pending
        assert gateway._expedited_event.is_set()

    def test_unknown_mac_returns_false(self, gateway: Any) -> None:
        """Unknown MAC should return False and not be added to pending."""
        result = gateway.request_expedited_poll("UNKNOWN:MAC")

        assert result is False
        assert "UNKNOWN:MAC" not in gateway._expedited_pending
        assert not gateway._expedited_event.is_set()

    def test_deduplicates_same_mac(self, gateway: Any, node_twin: Any) -> None:
        """Multiple requests for same MAC should only appear once in pending."""
        gateway.registered_nodes[node_twin.mac] = node_twin

        gateway.request_expedited_poll(node_twin.mac)
        gateway.request_expedited_poll(node_twin.mac)
        gateway.request_expedited_poll(node_twin.mac)

        assert len(gateway._expedited_pending) == 1


@pytest.mark.unit
class TestExpeditedPollLoop:
    """Tests for the _expedited_poll_loop background task."""

    @pytest.mark.asyncio
    async def test_event_wakes_loop_and_polls_node(self, gateway: Any, node_twin: Any, mock_rpc: Any) -> None:
        """When event fires, the loop should poll the requested node."""
        gateway.registered_nodes[node_twin.mac] = node_twin
        mock_rpc.send_rpc.return_value = {1: {1: False}}  # node.ledA1

        gateway.request_expedited_poll(node_twin.mac)
        await _run_expedited_loop_briefly(gateway)

        mock_rpc.send_rpc.assert_called_once()

    @pytest.mark.asyncio
    async def test_multiple_requests_same_mac_one_poll(self, gateway: Any, node_twin: Any, mock_rpc: Any) -> None:
        """Multiple expedited requests for same node should produce one poll."""
        gateway.registered_nodes[node_twin.mac] = node_twin
        mock_rpc.send_rpc.return_value = {1: {1: False}}

        gateway.request_expedited_poll(node_twin.mac)
        gateway.request_expedited_poll(node_twin.mac)
        gateway.request_expedited_poll(node_twin.mac)

        await _run_expedited_loop_briefly(gateway)

        assert mock_rpc.send_rpc.call_count == 1

    @pytest.mark.asyncio
    async def test_loop_blocks_without_event(self, gateway: Any, mock_rpc: Any) -> None:
        """Loop should block on event.wait(), not busy-loop or poll."""
        await _run_expedited_loop_briefly(gateway)

        mock_rpc.send_rpc.assert_not_called()

    @pytest.mark.asyncio
    async def test_multiple_distinct_nodes_polled(self, gateway: Any, mock_rpc: Any) -> None:
        """Multiple distinct nodes should all be polled."""
        nodes = []
        for i in range(3):
            twin = TransportNodeProxy(
                f"AA:BB:CC:DD:EE:{i:02X}",
                f"coap://[fe80::{i}]:5683",
                sync_manager=_make_dummy_sync_manager(),
            )
            twin.status = ConnectionStatus.ONLINE
            gateway.registered_nodes[twin.mac] = twin
            nodes.append(twin)

        mock_rpc.send_rpc.return_value = {1: {1: False}}

        for node in nodes:
            gateway.request_expedited_poll(node.mac)

        await _run_expedited_loop_briefly(gateway)

        assert mock_rpc.send_rpc.call_count == 3

    @pytest.mark.asyncio
    async def test_desired_properties_sent_on_expedited_poll(self, gateway: Any, node_twin: Any, mock_rpc: Any) -> None:
        """Expedited poll should include pending desired properties in the RPC call."""
        gateway.registered_nodes[node_twin.mac] = node_twin
        node_twin.set_desired_property(NODE_SET, "ledA1", True)
        mock_rpc.send_rpc.return_value = {1: {1: True}}

        gateway.request_expedited_poll(node_twin.mac)
        await _run_expedited_loop_briefly(gateway)

        call_args = mock_rpc.send_rpc.call_args
        rpc_args = call_args[0][2]
        # node=1, ledA1=1 → {1: {1: True}} in the desired slot. The args are a
        # fixed three slots under acknowledgement; what matters here is slot 0.
        assert rpc_args[0] == {1: {1: True}}

    @pytest.mark.asyncio
    async def test_property_transitions_pending_to_synced(self, gateway: Any, node_twin: Any, mock_rpc: Any) -> None:
        """After expedited poll, property should transition from PENDING to SYNCED.

        Uses do_id (RW + ORCHESTRATION_OWNED, integer key 6) instead of ledA1
        so the sync state survives delivery — plain fire-and-forget entries are
        dropped from _property_sync on SYNCED.
        """
        gateway.registered_nodes[node_twin.mac] = node_twin
        node_twin.set_desired_property(NODE_SET, "do_id", True)
        assert node_twin.get_property_sync_state(NODE_SET, "do_id").sync_status == SyncStatus.PENDING

        # Device responds (value doesn't matter — RPC success is acknowledgment)
        mock_rpc.send_rpc.return_value = {1: {6: False}}

        gateway.request_expedited_poll(node_twin.mac)
        await _run_expedited_loop_briefly(gateway)

        sync_state = node_twin.get_property_sync_state(NODE_SET, "do_id")
        assert sync_state.sync_status == SyncStatus.SYNCED
        assert sync_state.sent_at is not None

    @pytest.mark.asyncio
    async def test_stale_mac_ignored_gracefully(self, gateway: Any, node_twin: Any, mock_rpc: Any) -> None:
        """If a node is unregistered between request and processing, skip it."""
        gateway.registered_nodes[node_twin.mac] = node_twin
        gateway.request_expedited_poll(node_twin.mac)

        # Unregister the node before the loop processes it
        del gateway.registered_nodes[node_twin.mac]

        await _run_expedited_loop_briefly(gateway)

        mock_rpc.send_rpc.assert_not_called()
