# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration test: sync + alarm + rollout observers all fire from one MeshGateway.

Each observer has unit tests of its own in isolation; this
test verifies that when all three real factories are registered on the same
MeshGateway (as lifespan does in production), they ALL see the same
OFFLINE<->ONLINE transition and exception in one does not block the others.

Matches the production wiring topology:
  MeshGateway
    └── NodeStatusChangeObserver list
          ├── sync_manager_status_observer  (property sync recovery)
          ├── alarm_status_observer          (offline alarm raise and clear)
          └── rollout_recovery_observer      (firmware rollout recovery)
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.devices.use_cases.handlers.alarm_handler import make_alarm_status_observer
from src.core.devices.use_cases.handlers.rollout_recovery_handler import (
    make_rollout_recovery_observer,
)
from src.core.devices.use_cases.handlers.status_change_handler import (
    make_sync_manager_status_observer,
)
from src.core.devices.use_cases.property_sync_manager import CommandsManager
from src.mesh.feature_data import ConnectionStatus
from src.mesh.features_desc import NODE_SET
from src.mesh.gateway import MeshGateway
from src.mesh.node_proxy import TransportNodeProxy

pytestmark = pytest.mark.integration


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
def commands_manager() -> CommandsManager:
    return CommandsManager()


def _build_alarm_registry() -> Any:
    """Build a stub AlarmRegistry that records alarm activity per node."""
    registry = MagicMock()
    managers: dict[str, Any] = {}

    def _get_or_create(wid: str) -> Any:
        if wid not in managers:
            mgr = MagicMock()
            mgr.active = {}

            def _is_active(_node_id: str, _feature_set: str, alarm_id: int, _mgr: Any = mgr) -> bool:
                return bool(_mgr.active.get(alarm_id, False))

            def _process_events(events: list[Any], _mgr: Any = mgr) -> None:
                for ev in events:
                    _mgr.active[ev.alarm_id] = ev.is_active

            def _auto_clear(_node_id: str, _feature_set: str, alarm_id: int, _mgr: Any = mgr, **_kw: Any) -> None:
                _mgr.active.pop(alarm_id, None)

            mgr.is_alarm_active.side_effect = _is_active
            mgr.process_alarm_events.side_effect = _process_events
            mgr.auto_clear_alarm.side_effect = _auto_clear
            managers[wid] = mgr
        return managers[wid]

    registry.get_or_create.side_effect = _get_or_create
    registry._managers = managers
    return registry


def _build_node_registry(mac: str, node_id: str) -> Any:
    registry = MagicMock()
    registry.node_for_mac.side_effect = lambda m: node_id if m == mac else None
    return registry


def _build_rollout_coordinator() -> Any:
    coordinator = MagicMock()
    coordinator.recoveries = []

    def _on_recovered(mac: str) -> None:
        coordinator.recoveries.append(mac)

    coordinator.on_node_recovered.side_effect = _on_recovered
    return coordinator


@pytest.fixture
def gateway_with_all_observers(
    mock_rpc: Any,
    mock_udp_rpc: Any,
    commands_manager: CommandsManager,
) -> tuple[MeshGateway, Any, Any, Any]:
    """Gateway with the three real observer factories wired in.

    Returns (gateway, alarm_registry, rollout_coordinator, node_registry)
    so tests can assert on their observable state.
    """
    gw = MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        mesh_config={"rpc_timeout": 1.0, "max_failed_polls": 1},
    )

    alarm_registry = _build_alarm_registry()
    node_registry = _build_node_registry(
        mac="AA:BB:CC:DD:EE:FF",
        node_id="node-42",
    )
    rollout_coordinator = _build_rollout_coordinator()

    # Production order (see lifespan.py): sync, then alarm, then rollout.
    gw.register_status_change_observer(make_sync_manager_status_observer(commands_manager))
    gw.register_status_change_observer(make_alarm_status_observer(alarm_registry, node_registry))
    gw.register_status_change_observer(make_rollout_recovery_observer(rollout_coordinator))

    return gw, alarm_registry, rollout_coordinator, node_registry


@pytest.fixture
def node_twin(commands_manager: CommandsManager) -> Any:
    mac = "AA:BB:CC:DD:EE:FF"
    uri = "coap://[fe80::1]:5683"
    # Build twin and sync_manager in two steps: the sync_manager needs a node_status_ref,
    # and the twin needs the sync_manager — so create a placeholder proxy first.
    placeholder = MagicMock()
    placeholder.status = ConnectionStatus.ONLINE
    sync_manager = commands_manager.create_mesh_sync_manager(mac, placeholder)
    twin = TransportNodeProxy(node_mac=mac, node_uri=uri, sync_manager=sync_manager)
    twin.status = ConnectionStatus.ONLINE
    # Rewire the sync_manager's node_status_ref to point at the real twin so
    # mesh_svc_support helpers that read current status see the real value.
    placeholder.status = twin.status
    return twin


class TestAllThreeObserversFireTogether:
    """Confirm the sync, alarm and rollout observers all see the same real poll transitions."""

    @pytest.mark.asyncio
    async def test_offline_transition_fires_sync_and_alarm_observers(
        self,
        gateway_with_all_observers: tuple[MeshGateway, Any, Any, Any],
        node_twin: Any,
        mock_rpc: Any,
    ) -> None:
        """ONLINE→OFFLINE: sync observer marks property OFFLINE, alarm observer
        raises OFFLINE alarm, rollout observer does nothing (it ignores OFFLINE)."""
        gateway, alarm_registry, rollout_coordinator, _node_registry = gateway_with_all_observers

        gateway.registered_nodes[node_twin.mac] = node_twin
        # RW_NV (persistent) on purpose: only a standing instruction parks as
        # OFFLINE across a drop. A one-shot (e.g. ledA1) fails fast on the
        # missed poll instead (fail_one_shots_after_missed_poll).
        node_twin.set_desired_property(NODE_SET, "lat", 123)

        mock_rpc.send_rpc.side_effect = TimeoutError()
        await gateway.poll_node(node_twin)

        assert node_twin.status == ConnectionStatus.OFFLINE
        # Sync observer fired and property is now OFFLINE.
        state = node_twin.get_property_sync_state(NODE_SET, "lat")
        assert state is not None
        from src.core.devices.use_cases.commands.commands_domain import SyncStatus

        assert state.sync_status == SyncStatus.OFFLINE

        # Alarm observer fired and raised the offline alarm on the matched node.
        mgr = alarm_registry._managers.get("node-42")
        assert mgr is not None
        assert mgr.process_alarm_events.call_count == 1

        # Rollout observer correctly did nothing on OFFLINE.
        assert rollout_coordinator.recoveries == []

    @pytest.mark.asyncio
    async def test_online_recovery_fires_all_three_observers(
        self,
        gateway_with_all_observers: tuple[MeshGateway, Any, Any, Any],
        node_twin: Any,
        mock_rpc: Any,
    ) -> None:
        """OFFLINE→ONLINE: sync re-queues property, alarm auto-clears, rollout
        calls on_node_recovered once with the device MAC."""
        gateway, alarm_registry, rollout_coordinator, _node_registry = gateway_with_all_observers

        gateway.registered_nodes[node_twin.mac] = node_twin
        # RW_NV (persistent) on purpose — see the offline-transition test above.
        node_twin.set_desired_property(NODE_SET, "lat", 123)

        # Drive into OFFLINE first so the recovery path has something to reset.
        mock_rpc.send_rpc.side_effect = TimeoutError()
        await gateway.poll_node(node_twin)
        assert node_twin.status == ConnectionStatus.OFFLINE

        # Recovery poll.
        mock_rpc.send_rpc.side_effect = None
        mock_rpc.send_rpc.return_value = {1: {17: 0}}  # lat not yet applied on device
        await gateway.poll_node(node_twin)
        assert node_twin.status == ConnectionStatus.ONLINE

        # Sync observer re-queued the property. It is either PENDING (not yet
        # transmitted on this poll) or SYNCED (if CBOR path accepted it).
        from src.core.devices.use_cases.commands.commands_domain import SyncStatus

        state = node_twin.get_property_sync_state(NODE_SET, "lat")
        assert state is not None
        assert state.sync_status in (SyncStatus.PENDING, SyncStatus.SYNCED)

        # Alarm observer auto-cleared the offline alarm on recovery.
        mgr = alarm_registry._managers.get("node-42")
        assert mgr is not None
        assert mgr.auto_clear_alarm.call_count == 1

        # Rollout observer called on_node_recovered exactly once with the MAC.
        assert rollout_coordinator.recoveries == [node_twin.mac]

    @pytest.mark.asyncio
    async def test_exception_in_sync_observer_does_not_block_others(
        self,
        mock_rpc: Any,
        mock_udp_rpc: Any,
    ) -> None:
        """If the first observer throws, the second and third still fire.

        Uses a sync observer wrapper that raises to simulate a failure, with
        real alarm and rollout observers afterwards. Verifies exception
        isolation at the MeshGateway._notify_status_change layer.
        """
        gw = MeshGateway(
            rpc=mock_rpc,
            udp_rpc=mock_udp_rpc,
            mesh_config={"rpc_timeout": 1.0, "max_failed_polls": 1},
        )

        alarm_registry = _build_alarm_registry()
        node_registry = _build_node_registry(
            mac="AA:BB:CC:DD:EE:FF",
            node_id="node-42",
        )
        rollout_coordinator = _build_rollout_coordinator()

        def broken_sync_observer(_mac: str, _old: ConnectionStatus, _new: ConnectionStatus) -> None:
            msg = "sync observer blew up"
            raise RuntimeError(msg)

        gw.register_status_change_observer(broken_sync_observer)
        gw.register_status_change_observer(make_alarm_status_observer(alarm_registry, node_registry))
        gw.register_status_change_observer(make_rollout_recovery_observer(rollout_coordinator))

        dummy_sync_mgr = MagicMock()
        dummy_sync_mgr.get_pending_desired_data.return_value = {}
        dummy_sync_mgr.get_earliest_queue_time.return_value = None
        twin = TransportNodeProxy(
            node_mac="AA:BB:CC:DD:EE:FF",
            node_uri="coap://[fe80::1]:5683",
            sync_manager=dummy_sync_mgr,
        )
        twin.status = ConnectionStatus.ONLINE
        gw.registered_nodes[twin.mac] = twin

        # Drive OFFLINE.
        mock_rpc.send_rpc.side_effect = TimeoutError()
        await gw.poll_node(twin)
        assert twin.status == ConnectionStatus.OFFLINE

        # Alarm observer still fired despite broken sync observer before it.
        mgr = alarm_registry._managers.get("node-42")
        assert mgr is not None
        assert mgr.process_alarm_events.call_count == 1

        # Drive ONLINE.
        mock_rpc.send_rpc.side_effect = None
        mock_rpc.send_rpc.return_value = {1: {}}
        await gw.poll_node(twin)
        assert twin.status == ConnectionStatus.ONLINE

        # Rollout observer fired — proves exception isolation flows end-to-end.
        assert rollout_coordinator.recoveries == [twin.mac]
