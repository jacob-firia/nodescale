# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration tests for expedited poll latency.

These tests verify that the dedicated expedited poll loop dispatches
user-initiated property changes within milliseconds, not seconds.
"""

import asyncio
import contextlib
import time
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.devices.use_cases.commands.commands_domain import SyncStatus
from src.mesh.feature_data import ConnectionStatus
from src.mesh.features_desc import NODE_SET
from src.mesh.gateway import MeshGateway
from src.mesh.node_proxy import TransportNodeProxy


@pytest.fixture
def mock_rpc() -> Any:
    rpc = MagicMock()
    rpc.send_rpc = AsyncMock()

    async def _swt(uri, func, args, *, timeout, response_expected=True, probe=False, timing=None):
        return await asyncio.wait_for(
            rpc.send_rpc(uri, func, args, response_expected=response_expected),
            timeout=timeout,
        )

    rpc.send_rpc_with_timeout = AsyncMock(side_effect=_swt)
    return rpc


@pytest.fixture
def mock_udp_rpc() -> Any:
    udp_rpc = MagicMock()
    udp_rpc.register_handler = MagicMock()
    return udp_rpc


@pytest.fixture
def gateway(mock_rpc: Any, mock_udp_rpc: Any) -> Any:
    """Gateway with a very long polling interval to prove expedited doesn't wait."""
    return MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        mesh_config={
            "polling_interval": 60,  # 60 seconds — expedited must not wait for this
            "rpc_timeout": 1.0,
            "max_failed_polls": 3,
        },
    )


@pytest.fixture
def node_twin() -> Any:
    from src.core.devices.use_cases.property_sync_manager import PropertySyncManager

    mac = "AA:BB:CC:DD:EE:FF"
    twin = TransportNodeProxy(
        node_mac=mac,
        node_uri="coap://[fe80::1]:5683",
        sync_manager=PropertySyncManager(device_id=mac),
    )
    twin.status = ConnectionStatus.ONLINE
    return twin


@pytest.mark.integration
class TestExpeditedPollLatency:
    """Verify expedited polls fire within milliseconds, not on the poll interval."""

    @pytest.mark.asyncio
    async def test_expedited_poll_fires_within_200ms(self, gateway: Any, node_twin: Any, mock_rpc: Any) -> Any:
        """Expedited poll should fire within 200ms despite 60s polling interval."""
        gateway.registered_nodes[node_twin.mac] = node_twin
        mock_rpc.send_rpc.return_value = {1: {1: False}}

        poll_fired = asyncio.Event()
        original_poll = gateway.poll_node

        async def tracking_poll(node: Any) -> Any:
            poll_fired.set()
            return await original_poll(node)

        gateway.poll_node = tracking_poll

        # Start ONLY the expedited loop (not the main poll loop)
        expedited_task = asyncio.create_task(gateway._expedited_poll_loop())

        start = time.monotonic()
        gateway.request_expedited_poll(node_twin.mac)

        await asyncio.wait_for(poll_fired.wait(), timeout=1.0)
        elapsed = time.monotonic() - start

        expedited_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await expedited_task

        assert elapsed < 0.2, f"Expedited poll took {elapsed:.3f}s, expected < 0.2s"

    @pytest.mark.asyncio
    async def test_property_syncs_via_expedited_poll(self, gateway: Any, node_twin: Any, mock_rpc: Any) -> None:
        """Full sync lifecycle: set property → expedited poll → PENDING → delivered (one poll).

        ledA1 is PropAccess.RW (fire-and-forget / SKIP_VERIFY policy).  After
        delivery the property is SYNCED then removed from tracking — the sync
        state becomes None, which is the correct terminal state for fire-and-forget
        writes (Twin Wins H1 behaviour).
        """
        gateway.registered_nodes[node_twin.mac] = node_twin

        # Set desired property
        node_twin.set_desired_property(NODE_SET, "ledA1", True)
        assert node_twin.get_property_sync_state(NODE_SET, "ledA1").sync_status == SyncStatus.PENDING

        # Single expedited poll: device responds → fire-and-forget synced and removed
        mock_rpc.send_rpc.return_value = {1: {1: False}}  # Value doesn't matter
        gateway.request_expedited_poll(node_twin.mac)

        expedited_task = asyncio.create_task(gateway._expedited_poll_loop())
        await asyncio.sleep(0.15)

        # RW fire-and-forget: SYNCED on delivery then removed from tracking → None.
        sync_state = node_twin.get_property_sync_state(NODE_SET, "ledA1")
        assert sync_state is None, (
            f"Expected fire-and-forget ledA1 state to be None (removed after delivery); " f"got {sync_state!r}"
        )

        expedited_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await expedited_task
