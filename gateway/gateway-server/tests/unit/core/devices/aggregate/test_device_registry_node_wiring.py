# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""DeviceRegistry must push its NodeIndex into NodeRegistry
so NodeRegistry.node_for_mac resolves MACs to node IDs without the
caller needing a direct NodeIndex reference.
"""

from unittest.mock import MagicMock

import pytest

from src.core.devices.aggregate.device_aggregate import DeviceRegistry
from src.core.devices.device_domain import NodeIndex
from src.core.devices.node_domain import NodeRegistry

pytestmark = pytest.mark.unit


def test_device_registry_wires_node_index_into_node_registry() -> None:
    node_registry = NodeRegistry()
    node_index = NodeIndex()
    node_index.link("AA:BB:CC:DD:EE:01", "node-001")

    DeviceRegistry(
        node_registry=node_registry,
        commands_manager=MagicMock(),
        node_index=node_index,
    )

    # After DeviceRegistry.__init__ runs, NodeRegistry should be able to
    # resolve MAC → node_id via its own accessor.
    assert node_registry.node_for_mac("AA:BB:CC:DD:EE:01") == "node-001"
    assert node_registry.node_for_mac("AA:BB:CC:DD:EE:99") is None
