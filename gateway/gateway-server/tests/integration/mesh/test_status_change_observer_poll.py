# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration test: full ONLINE <-> OFFLINE loop fires the observer correctly.

Drives a MeshGateway with a mocked RPC across three poll cycles:
  1. Node starts ONLINE, RPC raises TimeoutError, threshold=1 -> OFFLINE.
  2. RPC continues to time out -> no additional notification (already OFFLINE).
  3. RPC returns a valid response -> ONLINE recovery.

Matches the scenario the test_property_sync_poll.py integration harness uses,
so it naturally runs alongside existing integration tests with no new fixtures.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway
from src.mesh.node_proxy import TransportNodeProxy

pytestmark = pytest.mark.integration


@pytest.fixture
def mock_rpc() -> Any:
    rpc = MagicMock()
    rpc.send_rpc = AsyncMock()

    async def _swt(uri, func, args, *, timeout, response_expected=True, probe=False, timing=None):
        # send_rpc_with_timeout shim — see test_property_sync_poll.py for
        # the rationale. Tests configure rpc.send_rpc and the helper
        # delegates so existing assertions keep working.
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
def gateway(mock_rpc: Any, mock_udp_rpc: Any) -> MeshGateway:
    # max_failed_polls=1 for fast transitions without slowing down the test.
    return MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        mesh_config={"rpc_timeout": 0.2, "max_failed_polls": 1},
        sync_manager_factory=lambda _mac, _ref: _make_dummy_sync_manager(),
    )


@pytest.fixture
def node(gateway: MeshGateway) -> TransportNodeProxy:
    twin = TransportNodeProxy(
        node_mac="AA:BB:CC:DD:EE:FF",
        node_uri="coap://[fe80::1]:5683",
        sync_manager=_make_dummy_sync_manager(),
    )
    twin.status = ConnectionStatus.ONLINE
    gateway.registered_nodes[twin.mac] = twin
    return twin


@pytest.mark.asyncio
async def test_full_offline_online_recovery_loop_fires_observer_twice(
    gateway: MeshGateway, node: TransportNodeProxy, mock_rpc: Any
) -> None:
    """End-to-end: observer sees exactly (ONLINE->OFFLINE) then (OFFLINE->ONLINE)."""
    transitions: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []

    def record(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        transitions.append((mac, old, new))

    gateway.register_status_change_observer(record)

    # Cycle 1: RPC times out. max_failed_polls=1 -> ONLINE transitions to OFFLINE.
    mock_rpc.send_rpc.side_effect = TimeoutError()
    await gateway.poll_node(node)
    assert node.status == ConnectionStatus.OFFLINE

    # Cycle 2: still timing out. Already OFFLINE -> no additional notification.
    await gateway.poll_node(node)
    assert node.status == ConnectionStatus.OFFLINE

    # Cycle 3: RPC recovers. OFFLINE -> ONLINE transition.
    mock_rpc.send_rpc.side_effect = None
    mock_rpc.send_rpc.return_value = {1: {}}
    await gateway.poll_node(node)
    assert node.status == ConnectionStatus.ONLINE

    assert transitions == [
        (node.mac, ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE),
        (node.mac, ConnectionStatus.OFFLINE, ConnectionStatus.ONLINE),
    ]


@pytest.mark.asyncio
async def test_two_observers_both_fire_in_registration_order(
    gateway: MeshGateway, node: TransportNodeProxy, mock_rpc: Any
) -> None:
    """AC #2 — multiple observers receive the same transition in registration order."""
    call_log: list[str] = []

    def first(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)
        call_log.append("first")

    def second(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)
        call_log.append("second")

    gateway.register_status_change_observer(first)
    gateway.register_status_change_observer(second)

    mock_rpc.send_rpc.side_effect = TimeoutError()
    await gateway.poll_node(node)

    assert call_log == ["first", "second"]


@pytest.mark.asyncio
async def test_observer_exception_does_not_prevent_gateway_from_continuing(
    gateway: MeshGateway, node: TransportNodeProxy, mock_rpc: Any
) -> None:
    """AC #4 — a broken observer must not crash the gateway or block subsequent polls."""

    def broken(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)
        raise RuntimeError("observer broke")

    gateway.register_status_change_observer(broken)

    mock_rpc.send_rpc.side_effect = TimeoutError()
    # Must not raise.
    await gateway.poll_node(node)
    assert node.status == ConnectionStatus.OFFLINE

    # Gateway must still be usable for the next poll cycle.
    mock_rpc.send_rpc.side_effect = None
    mock_rpc.send_rpc.return_value = {1: {}}
    await gateway.poll_node(node)
    assert node.status == ConnectionStatus.ONLINE
