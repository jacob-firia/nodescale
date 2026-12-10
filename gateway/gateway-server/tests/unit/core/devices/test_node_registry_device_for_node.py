# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for NodeRegistry.device_for_node reverse lookup."""

from __future__ import annotations

import pytest

from src.core.devices.device_domain import NodeIndex
from src.core.devices.node_domain import NodeRegistry

pytestmark = pytest.mark.unit


def test_device_for_node_returns_linked_device() -> None:
    reg = NodeRegistry()
    index = NodeIndex()
    index.link(device_id="mac-1", node_id="node-1")
    reg.set_node_index(index)
    assert reg.device_for_node("node-1") == "mac-1"


def test_device_for_node_returns_none_when_uncommissioned() -> None:
    reg = NodeRegistry()
    reg.set_node_index(NodeIndex())
    assert reg.device_for_node("wp-unknown") is None


def test_device_for_node_returns_none_without_index() -> None:
    # No NodeIndex attached (e.g. bare unit tests) → None, never raise.
    reg = NodeRegistry()
    assert reg.device_for_node("node-1") is None
