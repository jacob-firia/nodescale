# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Mock-node rebootTmo compliance: latch → consume → dark → return (sys_mon.c:297-316)."""

import asyncio
from unittest.mock import Mock, patch

import pytest

from src.mesh.features_desc import NODE_SET
from src.simulation.mock.core.base_node import MockNode

pytestmark = pytest.mark.unit


def _make_node() -> MockNode:
    """Create a MockNode with mocked RPC and alarm configs, matching test_ota_compliance.py."""
    mock_rpc = Mock()
    mock_rpc.register_handler = Mock()
    mock_udp = Mock()
    mock_udp.register_handler = Mock()
    with patch.object(MockNode, "_load_default_alarm_configs"):
        return MockNode("tst_node-99", mock_rpc, mock_udp)


@pytest.mark.asyncio
async def test_reboot_tmo_latches_goes_dark_and_returns():
    node = _make_node()
    # 0.5 s dark window with checks at t=1.2 and t=1.8 gives every assertion
    # a 300 ms margin against event-loop scheduling jitter on loaded runners.
    node.reboot_offline_duration = 0.5

    await node._process_desired_properties({NODE_SET: {"rebootTmo": 1}})

    assert node._reboot_task is not None  # latched
    assert node._online is True  # countdown phase: still up

    await asyncio.sleep(1.2)
    assert node._online is False  # dark (rebooting); window is [1.0, 1.5)

    await asyncio.sleep(0.6)
    assert node._online is True  # back up (since t=1.5)
    assert node._reboot_task is None


@pytest.mark.asyncio
async def test_zero_reboot_tmo_is_ignored():
    node = _make_node()
    await node._process_desired_properties({NODE_SET: {"rebootTmo": 0}})
    assert node._reboot_task is None


@pytest.mark.asyncio
async def test_second_write_while_latched_is_ignored():
    node = _make_node()
    node.reboot_offline_duration = 0.2
    await node._process_desired_properties({NODE_SET: {"rebootTmo": 1}})
    first_task = node._reboot_task
    await node._process_desired_properties({NODE_SET: {"rebootTmo": 30}})
    assert node._reboot_task is first_task  # countdown uncancellable, like firmware
    first_task.cancel()
