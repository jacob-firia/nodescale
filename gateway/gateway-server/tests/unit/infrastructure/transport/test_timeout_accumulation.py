# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for timeout accumulation — full stall simulation.

Simulates a mesh-wide failure: all nodes timeout for multiple
consecutive cycles. The count is health; nothing resets on it.
"""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import DEFAULT_MESH_ID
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


def _make_dummy_sync_manager() -> MagicMock:
    sm = MagicMock()
    sm.get_pending_desired_data.return_value = {}
    sm.get_earliest_queue_time.return_value = None
    return sm


@pytest.fixture
def gateway(mock_rpc: Any, mock_udp_rpc: Any) -> Any:
    return MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        mesh_config={
            "rpc_timeout": 0.1,
            "max_failed_polls": 50,
        },
        sync_manager_factory=lambda _mac, _ref: _make_dummy_sync_manager(),
    )


def _register_fleet(gateway: Any, count: Any = 7) -> None:
    """Register N online nodes (a small fleet by default)."""
    for i in range(count):
        mac = f"00:00:5E:EF:10:00:01:{i:02X}"
        twin = TransportNodeProxy(
            node_mac=mac,
            node_uri=f"coap://[fd12:3456::200:5eef:1000:01{i:02x}]:5683",
            sync_manager=_make_dummy_sync_manager(),
        )
        twin.status = ConnectionStatus.ONLINE
        gateway.registered_nodes[mac] = twin
        gateway.nodes_by_uri[twin.uri] = twin


async def _block_forever(*_a: Any, **_kw: Any) -> None:
    await asyncio.sleep(10)


@pytest.mark.unit
class TestTimeoutAccumulation:
    """End-to-end simulation of a whole mesh stalling."""

    async def test_full_stall_scenario(self, gateway: Any, mock_rpc: Any) -> None:
        """7 nodes all timeout: the counter climbs every cycle and nothing resets."""
        _register_fleet(gateway, 7)
        mock_rpc.send_rpc.side_effect = _block_forever

        for cycle in range(1, 7):
            await gateway.poll_all_once()
            assert gateway.sweeps[DEFAULT_MESH_ID].consecutive_all_timeout_cycles == cycle

        assert gateway.context_reset_count == 0
        assert gateway._context_reset_trigger == ""

    async def test_stall_then_recovery(self, gateway: Any, mock_rpc: Any) -> None:
        """A stall followed by a success zeroes the counter."""
        _register_fleet(gateway, 3)

        # 3 all-timeout cycles
        mock_rpc.send_rpc.side_effect = _block_forever
        for _ in range(3):
            await gateway.poll_all_once()
        assert gateway.sweeps[DEFAULT_MESH_ID].consecutive_all_timeout_cycles == 3

        # All nodes recover
        mock_rpc.send_rpc.side_effect = AsyncMock(return_value={1: {4: 100}})
        await gateway.poll_all_once()

        assert gateway.sweeps[DEFAULT_MESH_ID].consecutive_all_timeout_cycles == 0
        assert gateway.context_reset_count == 0

    async def test_poll_failure_log_enriched(self, gateway: Any, mock_rpc: Any) -> None:
        """Timeout poll failure entries include consecutive, the node's mesh and its stall_cycle."""
        _register_fleet(gateway, 1)
        mock_rpc.send_rpc.side_effect = _block_forever

        await gateway.poll_all_once()

        assert len(gateway._poll_failure_log) > 0
        entry = gateway._poll_failure_log[-1]
        assert entry["reason"] == "timeout"
        assert "consecutive" in entry
        assert entry["mesh"] == DEFAULT_MESH_ID
        assert entry["stall_cycle"] == 0  # Counted after poll_node, before the sweep's cycle ends
