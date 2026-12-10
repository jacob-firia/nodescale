# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pytest fixtures for firmware OTA update tests."""

from datetime import UTC, datetime
from unittest.mock import Mock

import pytest

from src.core.firmware.use_cases.firmware_provider import InMemoryFirmwareProvider
from src.testing.mock_firmware import create_mock_firmware_provider


@pytest.fixture
def mock_firmware_provider() -> InMemoryFirmwareProvider:
    """Create a mock firmware provider with pre-configured test versions.

    Pre-configured firmware versions:
    - main (main SoC): 1.0, 1.1, 2.0
    - coproc (coprocessor): 1.0, 1.5

    Returns:
        InMemoryFirmwareProvider ready for testing
    """
    return create_mock_firmware_provider()


@pytest.fixture
def mock_node_with_firmware() -> Mock:
    """Create a mock node object with firmware state for testing.

    The mock includes:
    - device_id: "test-node-1"
    - Current firmware versions (fw_main_cur=1.0, fw_coproc_cur=1.0)
    - Update target versions (fw_main_set=0.0, fw_coproc_set=0.0)
    - Update progress (fw_main_pct=0, fw_coproc_pct=0)
    - Online status and timing info

    Returns:
        Mock object simulating a node with firmware state
    """
    node = Mock()
    node.device_id = "test-node-1"
    node.online = True
    node.uri = "coap://[::1]:5683"
    node.last_response_time = datetime.now(UTC)

    # Current firmware versions
    node.fw_main_cur = 1.0
    node.fw_coproc_cur = 1.0

    # Update target versions (0.0 = no update requested)
    node.fw_main_set = 0.0
    node.fw_coproc_set = 0.0

    # Update progress (0-100)
    node.fw_main_pct = 0
    node.fw_coproc_pct = 0

    return node


@pytest.fixture
def mock_node_updating_firmware() -> Mock:
    """Create a mock node object in the middle of a firmware update.

    The mock includes:
    - device_id: "test-node-updating"
    - Current main-SoC version: 1.0
    - Target main-SoC version: 2.0
    - Update progress: 45%
    - Coprocessor not updating

    Returns:
        Mock object simulating a node during firmware update
    """
    node = Mock()
    node.device_id = "test-node-updating"
    node.online = True
    node.uri = "coap://[::1]:5684"
    node.last_response_time = datetime.now(UTC)

    # Current firmware versions
    node.fw_main_cur = 1.0
    node.fw_coproc_cur = 1.0

    # Main-SoC update in progress
    node.fw_main_set = 2.0
    node.fw_main_pct = 45

    # Coprocessor not updating
    node.fw_coproc_set = 0.0
    node.fw_coproc_pct = 0

    return node
