# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the node status-change observer mechanism.

Covers:
- Observer list storage on MeshGateway (ordered list, not a set)
- register_status_change_observer de-duplicates on identity
- _notify_status_change idempotent guard (old == new is a no-op)
- Observer exceptions isolated; subsequent observers still fire
- MeshService pending-list buffer + drain on start()
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway
from src.mesh.node_proxy import TransportNodeProxy
from src.mesh.service import MeshService

pytestmark = pytest.mark.unit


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
    """Return a MagicMock sync_manager with serializable defaults so CBOR
    encoding paths in observability decorators don't explode."""
    sm = MagicMock()
    sm.get_pending_desired_data.return_value = {}
    sm.get_earliest_queue_time.return_value = None
    return sm


def _dummy_sync_manager_factory(_mac: str, _node_status_ref: Any) -> MagicMock:
    """Tests don't exercise sync-manager behavior — a bare Mock suffices."""
    return _make_dummy_sync_manager()


@pytest.fixture
def gateway(mock_rpc: Any, mock_udp_rpc: Any) -> MeshGateway:
    return MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        sync_manager_factory=_dummy_sync_manager_factory,
    )


def test_gateway_starts_with_empty_observer_list(gateway: MeshGateway) -> None:
    assert gateway._status_change_observers == []


def test_register_status_change_observer_appends(gateway: MeshGateway) -> None:
    def obs(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)

    gateway.register_status_change_observer(obs)
    assert gateway._status_change_observers == [obs]


def test_register_duplicate_observer_is_noop(gateway: MeshGateway) -> None:
    def obs(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)

    gateway.register_status_change_observer(obs)
    gateway.register_status_change_observer(obs)
    assert gateway._status_change_observers == [obs]


def test_register_preserves_insertion_order(gateway: MeshGateway) -> None:
    calls: list[str] = []

    def first(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)
        calls.append("first")

    def second(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)
        calls.append("second")

    gateway.register_status_change_observer(first)
    gateway.register_status_change_observer(second)
    assert gateway._status_change_observers == [first, second]


def test_notify_fires_observer_with_mac_old_new(gateway: MeshGateway) -> None:
    calls: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []

    def record(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        calls.append((mac, old, new))

    gateway.register_status_change_observer(record)
    gateway._notify_status_change("mac-A", ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)

    assert calls == [("mac-A", ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)]


def test_notify_same_state_is_noop(gateway: MeshGateway) -> None:
    """_notify_status_change is a no-op when old == new (defence-in-depth)."""
    calls: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []

    def record(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        calls.append((mac, old, new))

    gateway.register_status_change_observer(record)
    gateway._notify_status_change("mac-A", ConnectionStatus.ONLINE, ConnectionStatus.ONLINE)
    gateway._notify_status_change("mac-B", ConnectionStatus.OFFLINE, ConnectionStatus.OFFLINE)

    assert calls == []


def test_notify_runs_observers_in_registration_order(gateway: MeshGateway) -> None:
    order: list[str] = []

    def first(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)
        order.append("first")

    def second(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)
        order.append("second")

    def third(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)
        order.append("third")

    gateway.register_status_change_observer(first)
    gateway.register_status_change_observer(second)
    gateway.register_status_change_observer(third)

    gateway._notify_status_change("mac", ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)
    assert order == ["first", "second", "third"]


def test_notify_continues_when_observer_raises(gateway: MeshGateway, caplog: pytest.LogCaptureFixture) -> None:
    """Exception in one observer must not prevent subsequent observers from firing."""
    import logging

    order: list[str] = []

    def bad(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)
        order.append("bad")
        raise RuntimeError("boom")

    def good(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)
        order.append("good")

    gateway.register_status_change_observer(bad)
    gateway.register_status_change_observer(good)

    with caplog.at_level(logging.ERROR, logger="src.mesh.gateway"):
        gateway._notify_status_change("mac-X", ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)

    assert order == ["bad", "good"]
    # Verify the failure was logged with an exception traceback.
    assert any(
        record.levelno == logging.ERROR and record.exc_info is not None for record in caplog.records
    ), f"Expected log.exception from observer error; got records: {caplog.records}"


def test_notify_with_no_observers_is_noop(gateway: MeshGateway) -> None:
    # Should not raise.
    gateway._notify_status_change("mac", ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def online_node() -> TransportNodeProxy:
    twin = TransportNodeProxy(
        node_mac="AA:BB:CC:DD:EE:01", node_uri="coap://[fd00::1]:5683", sync_manager=_make_dummy_sync_manager()
    )
    twin.status = ConnectionStatus.ONLINE
    return twin


@pytest.mark.anyio
async def test_poll_timeout_at_threshold_fires_online_to_offline(
    mock_rpc: Any, mock_udp_rpc: Any, online_node: TransportNodeProxy
) -> None:
    gateway = MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        mesh_config={"rpc_timeout": 0.1, "max_failed_polls": 1},
    )
    gateway.registered_nodes[online_node.mac] = online_node

    calls: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []

    def record(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        calls.append((mac, old, new))

    gateway.register_status_change_observer(record)
    mock_rpc.send_rpc.side_effect = TimeoutError()

    await gateway.poll_node(online_node)

    assert online_node.status == ConnectionStatus.OFFLINE
    assert calls == [(online_node.mac, ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)]


@pytest.mark.anyio
async def test_poll_generic_exception_at_threshold_fires_online_to_offline(
    mock_rpc: Any, mock_udp_rpc: Any, online_node: TransportNodeProxy
) -> None:
    gateway = MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        mesh_config={"rpc_timeout": 0.5, "max_failed_polls": 1},
    )
    gateway.registered_nodes[online_node.mac] = online_node

    calls: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []

    def record(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        calls.append((mac, old, new))

    gateway.register_status_change_observer(record)
    mock_rpc.send_rpc.side_effect = OSError("boom")

    await gateway.poll_node(online_node)

    assert online_node.status == ConnectionStatus.OFFLINE
    assert calls == [(online_node.mac, ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)]


@pytest.mark.anyio
async def test_poll_timeout_below_threshold_does_not_fire(
    mock_rpc: Any, mock_udp_rpc: Any, online_node: TransportNodeProxy
) -> None:
    gateway = MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        mesh_config={"rpc_timeout": 0.1, "max_failed_polls": 3},
    )
    gateway.registered_nodes[online_node.mac] = online_node

    calls: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []
    gateway.register_status_change_observer(lambda mac, old, new: calls.append((mac, old, new)))

    mock_rpc.send_rpc.side_effect = TimeoutError()
    await gateway.poll_node(online_node)

    assert online_node.status == ConnectionStatus.ONLINE  # 1 of 3 failures
    assert calls == []


@pytest.fixture
def offline_node() -> TransportNodeProxy:
    twin = TransportNodeProxy(
        node_mac="AA:BB:CC:DD:EE:02", node_uri="coap://[fd00::1]:5683", sync_manager=_make_dummy_sync_manager()
    )
    twin.status = ConnectionStatus.OFFLINE
    return twin


@pytest.mark.anyio
async def test_poll_success_from_offline_fires_offline_to_online(
    mock_rpc: Any, mock_udp_rpc: Any, offline_node: TransportNodeProxy
) -> None:
    gateway = MeshGateway(rpc=mock_rpc, udp_rpc=mock_udp_rpc, sync_manager_factory=_dummy_sync_manager_factory)
    gateway.registered_nodes[offline_node.mac] = offline_node

    calls: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []
    gateway.register_status_change_observer(lambda m, o, n: calls.append((m, o, n)))

    mock_rpc.send_rpc.return_value = {1: {}}  # valid response dict

    await gateway.poll_node(offline_node)

    assert offline_node.status == ConnectionStatus.ONLINE
    assert calls == [(offline_node.mac, ConnectionStatus.OFFLINE, ConnectionStatus.ONLINE)]


@pytest.mark.anyio
async def test_poll_success_from_online_does_not_fire(
    mock_rpc: Any, mock_udp_rpc: Any, online_node: TransportNodeProxy
) -> None:
    gateway = MeshGateway(rpc=mock_rpc, udp_rpc=mock_udp_rpc, sync_manager_factory=_dummy_sync_manager_factory)
    gateway.registered_nodes[online_node.mac] = online_node

    calls: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []
    gateway.register_status_change_observer(lambda m, o, n: calls.append((m, o, n)))

    mock_rpc.send_rpc.return_value = {1: {}}

    await gateway.poll_node(online_node)

    assert online_node.status == ConnectionStatus.ONLINE
    assert calls == []


@pytest.mark.anyio
async def test_poll_success_from_unknown_does_not_fire(mock_rpc: Any, mock_udp_rpc: Any) -> None:
    """First successful poll from UNKNOWN is discovery — not an ONLINE<->OFFLINE transition."""
    twin = TransportNodeProxy(
        node_mac="AA:BB:CC:DD:EE:03", node_uri="coap://[fd00::1]:5683", sync_manager=_make_dummy_sync_manager()
    )
    # Leave twin.status as UNKNOWN (default).

    gateway = MeshGateway(rpc=mock_rpc, udp_rpc=mock_udp_rpc, sync_manager_factory=_dummy_sync_manager_factory)
    gateway.registered_nodes[twin.mac] = twin

    calls: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []
    gateway.register_status_change_observer(lambda m, o, n: calls.append((m, o, n)))

    mock_rpc.send_rpc.return_value = {1: {}}

    await gateway.poll_node(twin)

    assert twin.status == ConnectionStatus.ONLINE
    assert calls == []  # UNKNOWN -> ONLINE is discovery, not a transition.


@pytest.mark.anyio
async def test_registration_of_offline_node_leaves_it_offline(
    mock_rpc: Any, mock_udp_rpc: Any, offline_node: TransportNodeProxy
) -> None:
    """A registration proves the node hears us, not that we can reach it.

    Only a poll reply brings a node online, so the alarm clear, the sync
    re-queue and the roll-out recovery all fire once, on that reply.
    """
    gateway = MeshGateway(rpc=mock_rpc, udp_rpc=mock_udp_rpc, sync_manager_factory=_dummy_sync_manager_factory)
    gateway.registered_nodes[offline_node.mac] = offline_node
    # The gateway has never seen a registration from this node, so this one
    # starts an episode and is processed, not ignored as a repeat.
    offline_node.failed_polls = 7

    calls: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []
    gateway.register_status_change_observer(lambda m, o, n: calls.append((m, o, n)))

    await gateway.handle_registration(("fd00::1", 0), [offline_node.mac])

    assert offline_node.status == ConnectionStatus.OFFLINE
    assert offline_node.failed_polls == 7
    assert offline_node.needs_full_read is True
    assert calls == []


@pytest.mark.anyio
async def test_re_registration_of_online_node_does_not_fire(
    mock_rpc: Any, mock_udp_rpc: Any, online_node: TransportNodeProxy
) -> None:
    gateway = MeshGateway(rpc=mock_rpc, udp_rpc=mock_udp_rpc, sync_manager_factory=_dummy_sync_manager_factory)
    gateway.registered_nodes[online_node.mac] = online_node
    # Force the duplicate-registration-window check to fall through by setting
    # last_response_time far enough in the past.
    online_node.last_response_time = 0.0

    calls: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []
    gateway.register_status_change_observer(lambda m, o, n: calls.append((m, o, n)))

    await gateway.handle_registration(("fd00::1", 0), [online_node.mac])

    assert online_node.status == ConnectionStatus.ONLINE
    assert calls == []


@pytest.mark.anyio
async def test_new_node_registration_does_not_fire(mock_rpc: Any, mock_udp_rpc: Any) -> None:
    """A new node starts OFFLINE until it answers; discovery is not a transition."""
    gateway = MeshGateway(rpc=mock_rpc, udp_rpc=mock_udp_rpc, sync_manager_factory=_dummy_sync_manager_factory)

    calls: list[tuple[str, ConnectionStatus, ConnectionStatus]] = []
    gateway.register_status_change_observer(lambda m, o, n: calls.append((m, o, n)))

    await gateway.handle_registration(("fd00::1", 0), ["AA:BB:CC:DD:EE:04"])

    assert "AA:BB:CC:DD:EE:04" in gateway.registered_nodes
    assert gateway.registered_nodes["AA:BB:CC:DD:EE:04"].status == ConnectionStatus.OFFLINE
    assert calls == []


# ---------------------------------------------------------------------------
# MeshService pending-list buffer + drain on start() (Tasks 11 & 12)
# ---------------------------------------------------------------------------


def test_mesh_service_buffers_observer_before_start() -> None:
    service = MeshService()  # gateway not yet constructed
    observer_calls: list[str] = []

    def obs(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)
        observer_calls.append(mac)

    service.register_status_change_observer(obs)

    # The observer goes into the pending list until start() is called.
    assert obs in service._pending_status_change_observers


def test_mesh_service_forwards_immediately_when_gateway_ready(mock_rpc: Any, mock_udp_rpc: Any) -> None:
    service = MeshService()
    service._gateway = MeshGateway(rpc=mock_rpc, udp_rpc=mock_udp_rpc, sync_manager_factory=_dummy_sync_manager_factory)

    def obs(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)

    service.register_status_change_observer(obs)

    # Forwarded straight to the gateway; pending list should not be used.
    assert obs in service._gateway._status_change_observers
    assert service._pending_status_change_observers == []


@pytest.mark.anyio
async def test_mesh_service_drains_pending_observers_on_start(mock_rpc: Any, mock_udp_rpc: Any) -> None:
    """Observers registered before start() are forwarded to the gateway during start()."""
    service = MeshService(rpc=mock_rpc, udp_rpc=mock_udp_rpc)

    def obs_a(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)

    def obs_b(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)

    service.register_status_change_observer(obs_a)
    service.register_status_change_observer(obs_b)
    assert len(service._pending_status_change_observers) == 2

    await service.start()

    assert service._gateway is not None
    assert obs_a in service._gateway._status_change_observers
    assert obs_b in service._gateway._status_change_observers
    # Observers were drained and the pending list was cleared.
    assert service._pending_status_change_observers == []

    # Tidy up — cancel any background tasks the service may have scheduled.
    await service.stop()
