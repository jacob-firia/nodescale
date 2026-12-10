# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration tests for property sync OFFLINE -> ONLINE recovery.

Covers the end-to-end scenario:
1. Property queued while node is online.
2. Poll times out; node is marked OFFLINE; property is marked OFFLINE.
3. Further polls while the node stays offline do NOT silently tick the
   property toward ERROR.
4. Node recovers; the status-change observer re-queues the property to
   PENDING.
5. Next successful poll transmits the write; the property reaches SYNCED.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.devices.use_cases.commands.commands_domain import SyncStatus
from src.core.devices.use_cases.handlers.status_change_handler import (
    make_sync_manager_status_observer,
)
from src.core.devices.use_cases.property_sync_manager import CommandsManager
from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway
from src.mesh.node_proxy import TransportNodeProxy


@pytest.fixture
def mock_rpc() -> Any:
    rpc = MagicMock()
    rpc.send_rpc = AsyncMock()

    async def _swt(uri, func, args, *, timeout, response_expected=True, probe=False, timing=None):
        # send_rpc_with_timeout shim — tests configure rpc.send_rpc and the
        # helper delegates so existing return_value/side_effect setups apply.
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


@pytest.fixture
def gateway(
    mock_rpc: Any,
    mock_udp_rpc: Any,
    commands_manager: CommandsManager,
) -> Any:
    gw = MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        mesh_config={
            "rpc_timeout": 1.0,
            "max_failed_polls": 1,  # Fast OFFLINE transition for tests
        },
    )
    # Register the property sync status observer.
    gw.register_status_change_observer(make_sync_manager_status_observer(commands_manager))
    return gw


@pytest.fixture
def node_twin(commands_manager: CommandsManager) -> Any:
    """Create a TransportNodeProxy wired to a real MeshCompatSyncManager."""
    mac = "AA:BB:CC:DD:EE:FF"
    # Build a placeholder node_status_ref first since sync_manager needs one
    # and the twin needs a sync_manager; then swap the twin in as the real ref.
    placeholder = MagicMock()
    placeholder.status = ConnectionStatus.ONLINE
    sync_manager = commands_manager.create_mesh_sync_manager(mac, placeholder)
    twin = TransportNodeProxy(
        node_mac=mac,
        node_uri="coap://[fe80::1]:5683",
        sync_manager=sync_manager,
    )
    twin.status = ConnectionStatus.ONLINE
    return twin


class TestPropertySyncRecovery:
    """OFFLINE -> ONLINE recovery, end to end."""

    @pytest.mark.asyncio
    async def test_write_survives_offline_recovery_and_reaches_synced(
        self,
        gateway: Any,
        node_twin: Any,
        mock_rpc: Any,
    ) -> None:
        """A write that enters OFFLINE during a transient outage
        eventually reaches SYNCED after the node reconnects, without the
        operator re-submitting the write.

        The subject is a stored setting (pwr.iLim, RW_NV). It has to be: a
        one-shot command is not held across an outage — nothing re-drives it on
        the operator's behalf — so "survives the outage and lands later" is a
        claim only an NV write can make.
        """
        # 1. Warm the manager with a plain successful poll.
        mock_rpc.send_rpc.return_value = {6: {10: 3.0}}
        await gateway.poll_node(node_twin)

        # 2. Queue the write we will follow through the outage.
        node_twin.set_desired_property("pwr", "iLim", 7.0)
        state = node_twin.get_property_sync_state("pwr", "iLim")
        assert state is not None
        assert state.sync_status == SyncStatus.PENDING

        # 3. Poll fails; with max_failed_polls=1 the node immediately goes
        #    OFFLINE and the observer should mark iLim OFFLINE.
        mock_rpc.send_rpc.side_effect = TimeoutError()
        await gateway.poll_node(node_twin)

        assert node_twin.status == ConnectionStatus.OFFLINE
        assert state.sync_status == SyncStatus.OFFLINE

        # 4. Drive several more polls while still offline. The property must
        #    NOT tick toward ERROR.
        for _ in range(6):
            await gateway.poll_node(node_twin)
        assert state.sync_status == SyncStatus.OFFLINE
        assert state.sync_status != SyncStatus.ERROR

        # 5. Node recovers: RPC succeeds; the observer flips offline -> online
        #    and re-queues iLim to PENDING. The device still reports the old
        #    value, so the write is sent but not yet settled.
        mock_rpc.send_rpc.side_effect = None
        mock_rpc.send_rpc.return_value = {6: {10: 3.0}}
        await gateway.poll_node(node_twin)

        assert node_twin.status == ConnectionStatus.ONLINE
        assert node_twin.get_property_sync_state("pwr", "iLim").sync_status == SyncStatus.PENDING

        # 6. The device stores the value and reports it back. Ingestion runs
        #    Twin Wins between polls in production; drive it directly here.
        mock_rpc.send_rpc.return_value = {6: {10: 7.0}}
        await gateway.poll_node(node_twin)
        node_twin._sync_manager.process_reported_values({"pwr": {"iLim": 7.0}})

        assert node_twin.get_property_sync_state("pwr", "iLim").sync_status == SyncStatus.SYNCED


class TestOfflinePropertyHolds:
    """An offline node's pending property waits; it does not fail."""

    @pytest.mark.asyncio
    async def test_offline_property_does_not_enter_error_state(
        self,
        gateway: Any,
        node_twin: Any,
        mock_rpc: Any,
    ) -> None:
        """An OFFLINE property must not silently tick to ERROR."""
        node_twin.set_desired_property("pwr", "iLim", 7.0)
        state = node_twin.get_property_sync_state("pwr", "iLim")
        assert state is not None

        # Node goes OFFLINE on the first failed poll (max_failed_polls=1).
        mock_rpc.send_rpc.side_effect = TimeoutError()
        await gateway.poll_node(node_twin)
        assert node_twin.status == ConnectionStatus.OFFLINE
        assert state.sync_status == SyncStatus.OFFLINE

        # Drive enough polls to blow past the default max_polls_before_error=5
        for _ in range(20):
            await gateway.poll_node(node_twin)
            assert state.sync_status != SyncStatus.ERROR, (
                f"Property ticked to ERROR on a stuck-offline node — "
                f"OFFLINE property ticked to ERROR again (status={state.sync_status})"
            )

        # End state: still OFFLINE, never ERROR.
        assert state.sync_status == SyncStatus.OFFLINE
