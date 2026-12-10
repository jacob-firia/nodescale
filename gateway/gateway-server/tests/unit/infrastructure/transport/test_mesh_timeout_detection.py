# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for a mesh's all-timeout detection in poll_all_once.

Verifies that a mesh's consecutive all-timeout poll cycles are tracked. The count is
health (the TX-wedge detector and the status surfaces read it); nothing
resets on it.
"""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import DEFAULT_MESH_ID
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
    udp_rpc = MagicMock()
    udp_rpc.register_handler = MagicMock()
    return udp_rpc


@pytest.fixture
def gateway(mock_rpc: Any, mock_udp_rpc: Any) -> Any:
    return MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        sync_manager_factory=_dummy_sync_manager_factory,
        mesh_config={
            "rpc_timeout": 0.1,
            "max_failed_polls": 50,  # High so nodes stay ONLINE during tests
        },
    )


def _register_nodes(gateway: Any, count: Any = 3) -> Any:
    """Register N online mock nodes."""
    nodes = []
    for i in range(count):
        mac = f"AA:BB:CC:DD:EE:{i:02X}"
        twin = TransportNodeProxy(
            node_mac=mac,
            node_uri=f"coap://[fe80::{i}]:5683",
            sync_manager=_make_dummy_sync_manager(),
        )
        twin.status = ConnectionStatus.ONLINE
        gateway.registered_nodes[mac] = twin
        gateway.nodes_by_uri[twin.uri] = twin
        nodes.append(twin)
    return nodes


def _stall_cycles(gateway: MeshGateway) -> int:
    return gateway.sweeps[DEFAULT_MESH_ID].consecutive_all_timeout_cycles


@pytest.mark.unit
class TestMeshTimeoutDetection:
    """Tests for a mesh's consecutive_all_timeout_cycles tracking."""

    async def test_all_timeout_increments_counter(self, gateway: Any, mock_rpc: Any) -> None:
        """When all nodes timeout, the mesh's stall counter increments."""
        _register_nodes(gateway, 3)

        # Make send_rpc block until cancelled by the 0.1s timeout
        async def _block_forever(*_a: Any, **_kw: Any) -> None:
            await asyncio.sleep(10)

        mock_rpc.send_rpc.side_effect = _block_forever

        await gateway.poll_all_once()
        assert _stall_cycles(gateway) == 1

        await gateway.poll_all_once()
        assert _stall_cycles(gateway) == 2

    async def test_mixed_results_resets_counter(self, gateway: Any, mock_rpc: Any) -> Any:
        """Any successful response resets the counter to zero."""
        _register_nodes(gateway, 3)

        # First cycle: all timeout
        async def _block_forever(*_a: Any, **_kw: Any) -> None:
            await asyncio.sleep(10)

        mock_rpc.send_rpc.side_effect = _block_forever
        await gateway.poll_all_once()
        assert _stall_cycles(gateway) == 1

        # Second cycle: one node responds
        call_count = 0

        async def mixed_response(*args: Any, **kwargs: Any) -> Any:
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return {1: {4: 100}}  # Success for first node
            await asyncio.sleep(10)  # Timeout for others
            return None

        mock_rpc.send_rpc.side_effect = mixed_response
        await gateway.poll_all_once()
        assert _stall_cycles(gateway) == 0

    async def test_a_long_stall_never_schedules_a_reset(self, gateway: Any, mock_rpc: Any) -> None:
        """However many cycles go silent, the context is left alone."""
        _register_nodes(gateway, 3)

        async def _block_forever(*_a: Any, **_kw: Any) -> None:
            await asyncio.sleep(10)

        mock_rpc.send_rpc.side_effect = _block_forever

        for _ in range(7):
            await gateway.poll_all_once()

        assert _stall_cycles(gateway) == 7
        assert gateway.context_reset_count == 0

    async def test_single_node_timeout_not_mesh_timeout(self, gateway: Any, mock_rpc: Any) -> Any:
        """Partial failure (some succeed) does not increment counter."""
        _register_nodes(gateway, 3)

        call_count = 0

        async def two_succeed(*args: Any, **kwargs: Any) -> Any:
            nonlocal call_count
            call_count += 1
            if call_count % 3 == 0:
                await asyncio.sleep(10)  # Third call always times out
            return {1: {4: 100}}  # Others succeed

        mock_rpc.send_rpc.side_effect = two_succeed
        await gateway.poll_all_once()
        assert _stall_cycles(gateway) == 0

    async def test_no_nodes_does_not_increment(self, gateway: Any, mock_rpc: Any) -> None:
        """Zero registered nodes should not increment the counter."""
        await gateway.poll_all_once()
        assert _stall_cycles(gateway) == 0
