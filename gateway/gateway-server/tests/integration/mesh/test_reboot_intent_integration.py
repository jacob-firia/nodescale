# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration: two-clock expected-down through the real poll pipeline.

The gateway runs with the devices context's real rules
(``ExpectedDownWindows``) behind its expected-down port.
"""

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.devices.use_cases.services.expected_down_windows import ExpectedDownWindows
from src.mesh.features_desc import NODE_SET
from src.mesh.mesh_sweep import DEFAULT_MESH_ID


@pytest.fixture
def node_registry():
    from src.core.devices.node_domain import NodeRegistry

    return NodeRegistry()


@pytest.fixture
def mock_mesh_gateway():
    from src.mesh.gateway import MeshGateway

    gw = MeshGateway(rpc=MagicMock(), udp_rpc=MagicMock())
    gw.rpc = MagicMock()
    gw.rpc.send_rpc_with_timeout = AsyncMock()
    return gw


def _with_windows(gateway, node_registry) -> ExpectedDownWindows:
    gateway.set_node_registry(node_registry)
    windows = ExpectedDownWindows(node_registry, settings=lambda: gateway.config)
    gateway.set_expected_down(windows)
    return windows


def _twin(device_id: str):
    twin = MagicMock()
    twin.mac = device_id
    twin.mesh_id = DEFAULT_MESH_ID
    twin.is_detached = False
    twin._sync_manager = MagicMock()
    twin._sync_manager.get_pending_desired_data.return_value = {}
    twin.record_poll_attempt = MagicMock()
    twin.record_failed_poll = MagicMock(return_value=False)
    twin.record_successful_response = MagicMock(return_value=False)
    return twin


@pytest.mark.integration
@pytest.mark.asyncio
async def test_armed_window_polls_until_skip_from_then_suppresses(mock_mesh_gateway, node_registry):
    """A delivered rebootTmo: node observable through the countdown, silent after."""
    device_id = "AA:BB:CC:DD:EE:FF"
    from src.core.devices.node_domain import Node

    node = Node(device_id)
    node_registry._nodes[device_id] = node
    _with_windows(mock_mesh_gateway, node_registry)
    mock_mesh_gateway.rpc.send_rpc_with_timeout = AsyncMock(return_value={})

    delivering = _twin(device_id)
    delivering._sync_manager.get_pending_desired_data.return_value = {NODE_SET: {"rebootTmo": 5}}
    await mock_mesh_gateway.poll_node(delivering)
    assert node.is_expected_down() is True
    assert node.is_poll_suppressed() is False  # skip_from = +6 s

    twin = _twin(device_id)
    await mock_mesh_gateway.poll_node(twin)
    twin.record_poll_attempt.assert_called_once()  # countdown phase: still polled
    mock_mesh_gateway.rpc.send_rpc_with_timeout.reset_mock()

    # Force the suppression phase without sleeping.
    status = node.expected_down_status()
    node.mark_expected_down(status.deadline_epoch, status.cause, skip_from_epoch=time.time() - 1)

    twin2 = _twin(device_id)
    await mock_mesh_gateway.poll_node(twin2)
    twin2.record_poll_attempt.assert_not_called()
    twin2.record_failed_poll.assert_not_called()
    mock_mesh_gateway.rpc.send_rpc_with_timeout.assert_not_called()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_expired_window_resumes_polling(mock_mesh_gateway, node_registry):
    """After deadline elapses, polling resumes and failures accumulate normally."""
    device_id = "BB:CC:DD:EE:FF:00"
    from src.core.devices.node_domain import Node

    node = Node(device_id)
    node_registry._nodes[device_id] = node
    mock_mesh_gateway.set_node_registry(node_registry)

    from src.core.devices.entities.expected_down import ExpectedDownStatus

    node._expected_down = ExpectedDownStatus(
        deadline_epoch=time.time() - 1,
        cause="operator_reboot",
        set_at_epoch=time.time() - 200,
        skip_from_epoch=time.time() - 195,
    )
    assert node.is_expected_down() is False  # fully expired, not merely pending
    assert node.is_poll_suppressed() is False

    twin = _twin(device_id)
    mock_mesh_gateway.rpc.send_rpc_with_timeout = AsyncMock(return_value={})

    await mock_mesh_gateway.poll_node(twin)

    twin.record_poll_attempt.assert_called_once()
    assert node.expected_down_status() is None  # gate cleared the stale window


@pytest.mark.integration
@pytest.mark.asyncio
async def test_a_seen_download_turns_the_next_failure_into_the_install_window(mock_mesh_gateway, node_registry):
    """Deliver fwMainSet, see the download, then the node goes dark: no failure counts, polls stop."""
    device_id = "CC:DD:EE:FF:00:11"
    from src.core.devices.node_domain import Node

    node = Node(device_id)
    node_registry._nodes[device_id] = node
    _with_windows(mock_mesh_gateway, node_registry)
    mock_mesh_gateway.rpc.send_rpc_with_timeout = AsyncMock(return_value={})

    delivering = _twin(device_id)
    delivering._sync_manager.get_pending_desired_data.return_value = {NODE_SET: {"fwMainSet": 2.0}}
    await mock_mesh_gateway.poll_node(delivering)
    with patch("src.mesh.gateway.decode_inbound_partial", return_value=({NODE_SET: {"fwMainPct": 42}}, {}, {})):
        await mock_mesh_gateway.poll_node(_twin(device_id))
    assert node.expected_down_status() is None  # a download in progress is no window yet

    mock_mesh_gateway.rpc.send_rpc_with_timeout = AsyncMock(side_effect=TimeoutError())
    dark = _twin(device_id)
    await mock_mesh_gateway.poll_node(dark)

    dark.record_failed_poll.assert_not_called()
    status = node.expected_down_status()
    assert status is not None
    assert status.cause == "ota_install"
    skipped = _twin(device_id)
    await mock_mesh_gateway.poll_node(skipped)
    skipped.record_poll_attempt.assert_not_called()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_the_window_timing_follows_the_gateway_config(mock_mesh_gateway, node_registry):
    """The product e2e tests shorten the windows through update_config."""
    device_id = "DD:EE:FF:00:11:22"
    from src.core.devices.node_domain import Node

    node = Node(device_id)
    node_registry._nodes[device_id] = node
    windows = _with_windows(mock_mesh_gateway, node_registry)
    mock_mesh_gateway.update_config({"reboot_rejoin_window": 1, "reboot_latch_slack": 0})

    windows.arm_reboot_window(device_id, 1)

    status = node.expected_down_status()
    assert status is not None
    assert abs(status.deadline_epoch - status.skip_from_epoch - 1) < 0.01
