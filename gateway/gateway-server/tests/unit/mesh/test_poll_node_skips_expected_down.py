# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests: poll_node gate honors the two-clock window."""

import time
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.mesh.mesh_sweep import DEFAULT_MESH_ID

pytestmark = pytest.mark.unit


def _make_node_twin(mac: str = "AA:BB:CC:DD:EE:FF"):
    twin = MagicMock()
    twin.mac = mac
    twin.mesh_id = DEFAULT_MESH_ID
    twin.uri = f"coap://[fd12::1]:{mac}"
    twin.is_detached = False
    twin._sync_manager = MagicMock()
    twin._sync_manager.get_pending_desired_data.return_value = {}
    twin.record_poll_attempt = MagicMock()
    twin.record_successful_response = MagicMock(return_value=False)
    twin.record_failed_poll = MagicMock(return_value=False)
    return twin


def _make_domain_node(*, suppressed: bool, status=None):
    dn = MagicMock()
    dn.is_poll_suppressed.return_value = suppressed
    dn.expected_down_status.return_value = status
    dn.clear_expected_down = MagicMock()
    return dn


def _expired_status():
    from src.core.devices.entities.expected_down import ExpectedDownStatus

    return ExpectedDownStatus(
        deadline_epoch=time.time() - 1,
        cause="operator_reboot",
        set_at_epoch=time.time() - 200,
        skip_from_epoch=time.time() - 195,
    )


def _pending_status():
    from src.core.devices.entities.expected_down import ExpectedDownStatus

    return ExpectedDownStatus(
        deadline_epoch=time.time() + 300,
        cause="operator_reboot",
        set_at_epoch=time.time(),
        skip_from_epoch=time.time() + 60,
    )


class TestPollNodeGate:
    def _make_gateway(self, domain_node):
        from src.mesh.gateway import MeshGateway

        rpc = MagicMock()
        rpc.send_rpc_with_timeout = AsyncMock(return_value={})
        gw = MeshGateway(rpc=rpc, udp_rpc=MagicMock())
        registry = MagicMock()
        registry.get.return_value = domain_node
        registry.get_feature_data_snapshot.return_value = {}
        gw.set_node_registry(registry)
        return gw

    @pytest.mark.asyncio
    async def test_poll_skipped_while_suppressed(self):
        dn = _make_domain_node(suppressed=True)
        gw = self._make_gateway(dn)
        twin = _make_node_twin()

        result = await gw.poll_node(twin)

        assert result is None
        twin.record_poll_attempt.assert_not_called()
        twin.record_failed_poll.assert_not_called()
        gw.rpc.send_rpc_with_timeout.assert_not_called()

    @pytest.mark.asyncio
    async def test_poll_proceeds_while_window_pending(self):
        """Armed window, skip_from in the future — node stays observable."""
        dn = _make_domain_node(suppressed=False, status=_pending_status())
        gw = self._make_gateway(dn)
        twin = _make_node_twin()

        await gw.poll_node(twin)

        twin.record_poll_attempt.assert_called_once()
        gw.rpc.send_rpc_with_timeout.assert_called_once()
        dn.clear_expected_down.assert_not_called()

    @pytest.mark.asyncio
    async def test_expired_window_cleared_with_warning_and_poll_proceeds(self):
        dn = _make_domain_node(suppressed=False, status=_expired_status())
        gw = self._make_gateway(dn)
        twin = _make_node_twin()

        await gw.poll_node(twin)

        dn.clear_expected_down.assert_called_once()
        twin.record_poll_attempt.assert_called_once()

    @pytest.mark.asyncio
    async def test_poll_proceeds_when_registry_is_none(self):
        from src.mesh.gateway import MeshGateway

        rpc = MagicMock()
        rpc.send_rpc_with_timeout = AsyncMock(return_value={})
        gw = MeshGateway(rpc=rpc, udp_rpc=MagicMock())
        twin = _make_node_twin()

        await gw.poll_node(twin)

        twin.record_poll_attempt.assert_called_once()

    @pytest.mark.asyncio
    async def test_poll_proceeds_with_no_window(self):
        """No expected-down window — the common case — polls normally."""
        dn = _make_domain_node(suppressed=False, status=None)
        gw = self._make_gateway(dn)
        twin = _make_node_twin()

        await gw.poll_node(twin)

        twin.record_poll_attempt.assert_called_once()
        dn.clear_expected_down.assert_not_called()
