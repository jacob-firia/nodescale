# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for NodeRegistry.node_for_mac — the accessor the alarm status
observer uses to resolve MAC → node_id."""

import pytest

from src.core.devices.node_domain import NodeRegistry

pytestmark = pytest.mark.unit


def test_node_for_mac_returns_none_when_no_index() -> None:
    reg = NodeRegistry()
    assert reg.node_for_mac("AA:BB:CC:DD:EE:01") is None


def test_node_for_mac_returns_node_id_when_indexed() -> None:
    from src.core.devices.device_domain import NodeIndex

    idx = NodeIndex()
    idx.link("AA:BB:CC:DD:EE:01", "node-001")

    reg = NodeRegistry()
    reg.set_node_index(idx)

    assert reg.node_for_mac("AA:BB:CC:DD:EE:01") == "node-001"


def test_node_for_mac_returns_none_for_unknown_mac() -> None:
    from src.core.devices.device_domain import NodeIndex

    idx = NodeIndex()
    idx.link("AA:BB:CC:DD:EE:01", "node-001")

    reg = NodeRegistry()
    reg.set_node_index(idx)

    assert reg.node_for_mac("AA:BB:CC:DD:EE:99") is None
