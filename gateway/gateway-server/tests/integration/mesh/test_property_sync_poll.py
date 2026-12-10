# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration tests for property sync tracking during poll_node().

The behaviour under test splits by access class, and the split is the point:

- **RW (fire-and-forget, e.g. node.ledA1)** — a one-shot command. The transport
  ACK settles it: the state is marked SYNCED and the desired entry is dropped,
  so the API stops advertising a target that no longer exists. A send that fails
  is a final verdict (ERROR), not something to keep retrying.
- **RW_NV (await-echo, e.g. node.coprocAnt)** — a stored setting. An ACK says the
  request arrived, not that the device stored it, so the state stays PENDING
  until the device reports the value back. That echo arrives through ingestion
  (process_reported_values), which production runs between polls and these tests
  invoke directly.

Anything asserting an RW property is still tracked after a successful poll is
asserting the pre-split behaviour.

One trap worth naming: RW_NV is not sufficient on its own. The properties in
ORCHESTRATION_OWNED (fwMainSet, fwCoprocSet, fwMainCmt, do_id) settle on the ACK like a
one-shot — an orchestrator drives them and owns the retry — while keeping their
entry. Pick an ordinary stored setting when testing the echo path.
"""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.devices.use_cases.commands.commands_domain import SyncStatus
from src.core.devices.use_cases.property_sync_manager import CommandsManager
from src.mesh.feature_data import ConnectionStatus
from src.mesh.features_desc import NODE_SET
from src.mesh.gateway import MeshGateway
from src.mesh.node_proxy import TransportNodeProxy

# Feature set/property mapping from features_desc.py:
# node (key=1): ledA1(1, RW), ledA2(2, RW), ledB1(3), do_id(6),
#                fwMainSet(11, RW_NV but orchestration-owned), coprocAnt(25, RW_NV)
# envsns (key=64): air_temp(1)


@pytest.fixture
def mock_rpc() -> Any:
    """Create a mock RPC that can be configured per-test."""
    rpc = MagicMock()
    rpc.send_rpc = AsyncMock()

    async def _swt(uri, func, args, *, timeout, response_expected=True, probe=False, timing=None):
        # send_rpc_with_timeout shim: tests configure rpc.send_rpc via
        # return_value or side_effect, and the helper delegates here so
        # those configurations stay authoritative under the new call path.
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
def commands_manager() -> CommandsManager:
    return CommandsManager()


@pytest.fixture
def gateway(mock_rpc: Any, mock_udp_rpc: Any) -> Any:
    """Create a MeshGateway with mocked RPC."""
    return MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        mesh_config={
            "rpc_timeout": 1.0,  # Short timeout for tests
            "max_failed_polls": 3,
        },
    )


@pytest.fixture
def node_twin(commands_manager: CommandsManager) -> Any:
    """Create a TransportNodeProxy backed by a real MeshCompatSyncManager."""
    mac = "AA:BB:CC:DD:EE:FF"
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


class TestOneShotCommands:
    """RW properties: the ACK is the whole story, and then the target is gone."""

    @pytest.mark.asyncio
    async def test_successful_send_settles_and_drops_the_target(
        self, gateway: Any, node_twin: Any, mock_rpc: Any
    ) -> None:
        node_twin.set_desired_property(NODE_SET, "ledA1", True)
        assert node_twin.get_property_sync_state(NODE_SET, "ledA1").sync_status == SyncStatus.PENDING

        # The reported value deliberately disagrees with what was asked for. It
        # makes no difference: a one-shot is settled by the device answering,
        # not by the device agreeing.
        mock_rpc.send_rpc.return_value = {1: {1: False}}
        await gateway.poll_node(node_twin)

        # No entry left at all. A dropped target is how the API stops reporting
        # a desired value for a command that has already been carried out.
        assert node_twin.get_property_sync_state(NODE_SET, "ledA1") is None

    @pytest.mark.asyncio
    async def test_a_failed_send_is_a_final_verdict(self, gateway: Any, node_twin: Any, mock_rpc: Any) -> None:
        # Three misses are allowed before the node is called offline, so this
        # failure is decided on the command's own terms, not the node's.
        gateway.update_config({"max_failed_polls": 3})
        node_twin.set_desired_property(NODE_SET, "ledA1", True)

        mock_rpc.send_rpc.side_effect = TimeoutError()
        await gateway.poll_node(node_twin)

        assert node_twin.status == ConnectionStatus.ONLINE
        # ERROR rather than PENDING: nothing is going to re-drive a one-shot, so
        # leaving it pending would describe a delivery that is not being
        # attempted. Re-issuing belongs to whoever owns the command.
        assert node_twin.get_property_sync_state(NODE_SET, "ledA1").sync_status == SyncStatus.ERROR


class TestStoredSettingsAwaitTheEcho:
    """RW_NV properties: only the device saying the value back settles a write."""

    @pytest.mark.asyncio
    async def test_ack_alone_leaves_the_write_pending(self, gateway: Any, node_twin: Any, mock_rpc: Any) -> None:
        node_twin.set_desired_property(NODE_SET, "coprocAnt", 1)

        # Device answers the poll, still reporting the old value.
        mock_rpc.send_rpc.return_value = {1: {25: 0}}
        await gateway.poll_node(node_twin)

        sync_state = node_twin.get_property_sync_state(NODE_SET, "coprocAnt")
        assert sync_state.sync_status == SyncStatus.PENDING
        # Sent, though — the ACK is recorded even where it does not settle.
        assert sync_state.sent_at is not None

    @pytest.mark.asyncio
    async def test_the_echo_settles_it(self, gateway: Any, node_twin: Any, mock_rpc: Any) -> None:
        node_twin.set_desired_property(NODE_SET, "coprocAnt", 1)
        mock_rpc.send_rpc.return_value = {1: {25: 0}}
        await gateway.poll_node(node_twin)

        # Ingestion is what runs Twin Wins in production; the gateway handles
        # only the delivery side, so drive it directly.
        node_twin._sync_manager.process_reported_values({NODE_SET: {"coprocAnt": 1}})

        assert node_twin.get_property_sync_state(NODE_SET, "coprocAnt").sync_status == SyncStatus.SYNCED

    @pytest.mark.asyncio
    async def test_a_settled_write_stays_settled_across_polls(
        self, gateway: Any, node_twin: Any, mock_rpc: Any
    ) -> None:
        node_twin.set_desired_property(NODE_SET, "coprocAnt", 1)
        mock_rpc.send_rpc.return_value = {1: {25: 1}}
        await gateway.poll_node(node_twin)
        node_twin._sync_manager.process_reported_values({NODE_SET: {"coprocAnt": 1}})
        assert node_twin.get_property_sync_state(NODE_SET, "coprocAnt").sync_status == SyncStatus.SYNCED

        await gateway.poll_node(node_twin)
        node_twin._sync_manager.process_reported_values({NODE_SET: {"coprocAnt": 1}})
        assert node_twin.get_property_sync_state(NODE_SET, "coprocAnt").sync_status == SyncStatus.SYNCED

    @pytest.mark.asyncio
    async def test_drift_reopens_a_settled_write(self, gateway: Any, node_twin: Any, mock_rpc: Any) -> None:
        """Twin Wins: the twin's target outranks whatever the device reports.

        A stored setting that comes back different after it settled means
        something overwrote it on the device — a reboot to defaults, a local
        control, another writer. The gateway re-queues rather than adopting the
        device's value, because the target is the operator's stated intent.
        """
        node_twin.set_desired_property(NODE_SET, "coprocAnt", 1)
        mock_rpc.send_rpc.return_value = {1: {25: 1}}
        await gateway.poll_node(node_twin)
        node_twin._sync_manager.process_reported_values({NODE_SET: {"coprocAnt": 1}})
        assert node_twin.get_property_sync_state(NODE_SET, "coprocAnt").sync_status == SyncStatus.SYNCED

        node_twin._sync_manager.process_reported_values({NODE_SET: {"coprocAnt": 0}})

        assert node_twin.get_property_sync_state(NODE_SET, "coprocAnt").sync_status == SyncStatus.PENDING


class TestPollMarksOfflineOnTimeout:
    """What a node going offline does, and does not do, to a tracked write."""

    @pytest.mark.asyncio
    async def test_a_settled_write_survives_the_node_going_offline(
        self, gateway: Any, node_twin: Any, mock_rpc: Any
    ) -> None:
        gateway.update_config({"max_failed_polls": 1})

        node_twin.set_desired_property(NODE_SET, "coprocAnt", 1)
        mock_rpc.send_rpc.return_value = {1: {25: 1}}
        await gateway.poll_node(node_twin)
        node_twin._sync_manager.process_reported_values({NODE_SET: {"coprocAnt": 1}})
        assert node_twin.get_property_sync_state(NODE_SET, "coprocAnt").sync_status == SyncStatus.SYNCED

        mock_rpc.send_rpc.side_effect = TimeoutError()
        await gateway.poll_node(node_twin)

        # The device is unreachable, not un-written. Losing contact says nothing
        # about a value it already stored and echoed.
        assert node_twin.status == ConnectionStatus.OFFLINE
        assert node_twin.get_property_sync_state(NODE_SET, "coprocAnt").sync_status == SyncStatus.SYNCED

    @pytest.mark.asyncio
    async def test_an_unechoed_write_is_marked_offline(self, gateway: Any, node_twin: Any, mock_rpc: Any) -> None:
        gateway.update_config({"max_failed_polls": 1})

        node_twin.set_desired_property(NODE_SET, "coprocAnt", 1)
        assert node_twin.get_property_sync_state(NODE_SET, "coprocAnt").sync_status == SyncStatus.PENDING

        mock_rpc.send_rpc.side_effect = TimeoutError()
        await gateway.poll_node(node_twin)

        assert node_twin.status == ConnectionStatus.OFFLINE
        # OFFLINE rather than ERROR: the write has not failed, it is waiting for
        # a device to come back and take it.
        assert node_twin.get_property_sync_state(NODE_SET, "coprocAnt").sync_status == SyncStatus.OFFLINE

    @pytest.mark.asyncio
    async def test_one_missed_poll_does_not_disturb_a_pending_write(
        self, gateway: Any, node_twin: Any, mock_rpc: Any
    ) -> None:
        gateway.update_config({"max_failed_polls": 3})

        node_twin.set_desired_property(NODE_SET, "coprocAnt", 1)
        assert node_twin.get_property_sync_state(NODE_SET, "coprocAnt").sync_status == SyncStatus.PENDING

        mock_rpc.send_rpc.side_effect = TimeoutError()
        await gateway.poll_node(node_twin)

        assert node_twin.status == ConnectionStatus.ONLINE
        assert node_twin.get_property_sync_state(NODE_SET, "coprocAnt").sync_status == SyncStatus.PENDING


class TestPollIntegrationWithPendingData:
    """Tests for poll_node() interaction with pending data format."""

    @pytest.mark.asyncio
    async def test_poll_sends_pending_data_to_device(self, gateway: Any, node_twin: Any, mock_rpc: Any) -> None:
        """Verify pending data is sent in the correct format."""
        node_twin.set_desired_property(NODE_SET, "ledA1", True)
        node_twin.set_desired_property(NODE_SET, "ledA2", True)

        mock_rpc.send_rpc.return_value = {1: {1: True, 2: True}}

        await gateway.poll_node(node_twin)

        # Verify send_rpc was called with the encoded pending data
        mock_rpc.send_rpc.assert_called_once()
        call_args = mock_rpc.send_rpc.call_args
        assert call_args[0][0] == node_twin.uri
        assert call_args[0][1] == "get"
        # Slot 0 carries the pending data (encoded with int keys)
        rpc_args = call_args[0][2]
        # node=1, ledA1=1, ledA2=2
        assert rpc_args[0] == {1: {1: True, 2: True}}

    @pytest.mark.asyncio
    async def test_poll_without_pending_data_sends_empty_slots(
        self, gateway: Any, node_twin: Any, mock_rpc: Any
    ) -> None:
        """Nothing pending means empty slots, not a shorter arg list.

        The args are a fixed three elements — the third carries
        the acknowledgement, which has to be present on every poll for the
        node to release its retained changes.
        """
        mock_rpc.send_rpc.return_value = {1: {1: False}}

        await gateway.poll_node(node_twin)

        call_args = mock_rpc.send_rpc.call_args
        assert call_args[0][2] == [{}, {}, None]


class TestSyncReadsAccumulatedTwinState:
    """Sync reads accumulated twin state, not the differential response."""

    @pytest.mark.asyncio
    async def test_property_stays_synced_when_absent_from_differential(
        self, gateway: Any, node_twin: Any, mock_rpc: Any
    ) -> None:
        """A settled write must survive polls that simply do not mention it.

        process_reported_values() is handed the accumulated twin state, not the
        differential poll response (changed properties only): from the latter, a
        settled property absent from a later response would arrive as
        reported=None, read as a mismatch, and walk the write back to ERROR.
        """
        node_twin.set_desired_property(NODE_SET, "coprocAnt", 1)

        mock_rpc.send_rpc.return_value = {1: {25: 1}}
        await gateway.poll_node(node_twin)
        node_twin._sync_manager.process_reported_values({NODE_SET: {"coprocAnt": 1}})
        assert node_twin.get_property_sync_state(NODE_SET, "coprocAnt").sync_status == SyncStatus.SYNCED

        # Differential response carries only temperature data (envsns key=64).
        mock_rpc.send_rpc.return_value = {64: {1: 25.0}}
        await gateway.poll_node(node_twin)

        assert node_twin.get_property_sync_state(NODE_SET, "coprocAnt").sync_status == SyncStatus.SYNCED


class TestReportedNoneNotDrift:
    """An explicitly-None reported value is silence, not disagreement."""

    @pytest.mark.asyncio
    async def test_synced_property_stays_synced_when_explicit_none_in_report(
        self, gateway: Any, node_twin: Any, mock_rpc: Any
    ) -> None:
        """None means "not included in this response", not "device says otherwise".

        The distinction is invisible to a plain equality check: pre-fix,
        ``values_equal(1, None)`` returned False and re-queued a write that
        was perfectly fine.
        """
        node_twin.set_desired_property(NODE_SET, "coprocAnt", 1)

        mock_rpc.send_rpc.return_value = {1: {25: 1}}
        await gateway.poll_node(node_twin)
        node_twin._sync_manager.process_reported_values({NODE_SET: {"coprocAnt": 1}})
        assert node_twin.get_property_sync_state(NODE_SET, "coprocAnt").sync_status == SyncStatus.SYNCED

        node_twin._sync_manager.process_reported_values({NODE_SET: {"coprocAnt": None}})

        assert node_twin.get_property_sync_state(NODE_SET, "coprocAnt").sync_status == SyncStatus.SYNCED
