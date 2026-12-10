# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Shared fixtures for mock/core unit tests.

MockNode's RPC handlers require register_handler mocks, and its
default alarm configs pull in a JSON file that's not guaranteed to be
present in every test environment. This module provides the single
authoritative factory, so tests don't fork copies of the same setup.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import Mock, patch

import pytest

from src.simulation.mock.core.base_node import MockNode

if TYPE_CHECKING:
    from collections.abc import Callable


def build_mock_node(cls: type[MockNode] = MockNode, device_id: str = "test-node") -> MockNode:
    """Build ``cls`` with RPC + alarm-config stubs.

    A product's tests that need a node subclass (one that runs a firmware
    monitor, say) build it through here, so the stubbing stays in one place.
    """
    mock_rpc = Mock()
    mock_rpc.register_handler = Mock()
    mock_udp = Mock()
    mock_udp.register_handler = Mock()
    with patch.object(MockNode, "_load_default_alarm_configs"):
        return cls(device_id, mock_rpc, mock_udp)


@pytest.fixture
def make_mock_node() -> Callable[..., MockNode]:
    """Return a factory for MockNode instances with RPC + alarm-config stubs.

    Example:
        def test_something(make_mock_node):
            node = make_mock_node()
            ...
    """

    def _factory(device_id: str = "test-node") -> MockNode:
        return build_mock_node(MockNode, device_id)

    return _factory
