# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The mock device models `node.commissioned` as firmware will.

The gateway is being built against this property ahead of the firmware that
owns it, so every gateway-side test of commissioning runs against this mock.
If the mock reported the flag but never stored a write — or stored it but
reported a constant — the gateway tests above it would pass while proving
nothing. These are the three behaviours that keep that honest: it reports, it
accepts a write, and the write is what it reports back.

Reboot survival is asserted next to the other NV properties in
``test_power_cycle_reboot.py``.
"""

from __future__ import annotations

from unittest.mock import Mock, patch

import pytest

from src.core.devices.constants.commissioned_property import (
    COMMISSIONED_DEFAULT,
    COMMISSIONED_FEATURE_SET,
    COMMISSIONED_PROPERTY,
)
from src.simulation.mock.core.base_node import MockNode

pytestmark = pytest.mark.unit


def _make_node() -> MockNode:
    mock_rpc = Mock()
    mock_rpc.register_handler = Mock()
    mock_udp = Mock()
    mock_udp.register_handler = Mock()
    with patch.object(MockNode, "_load_default_alarm_configs"):
        return MockNode("tst_node-99", mock_rpc, mock_udp)


def test_a_fresh_device_reports_not_commissioned() -> None:
    """The boot value the gateway must see on a newly discovered node."""
    node = _make_node()

    data = node._generate_node_data()

    assert data[COMMISSIONED_PROPERTY] == COMMISSIONED_DEFAULT


@pytest.mark.asyncio
async def test_a_commissioning_write_is_reported_back() -> None:
    node = _make_node()

    await node._process_desired_properties({COMMISSIONED_FEATURE_SET: {COMMISSIONED_PROPERTY: True}})

    assert node._generate_node_data()[COMMISSIONED_PROPERTY] is True


@pytest.mark.asyncio
async def test_decommissioning_is_reported_back_too() -> None:
    """Clearing the flag has to round-trip as well as setting it — a mock that
    only ever latched True would make every decommission test a false pass."""
    node = _make_node()
    await node._process_desired_properties({COMMISSIONED_FEATURE_SET: {COMMISSIONED_PROPERTY: True}})

    await node._process_desired_properties({COMMISSIONED_FEATURE_SET: {COMMISSIONED_PROPERTY: False}})

    assert node._generate_node_data()[COMMISSIONED_PROPERTY] is False
