# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for src/core/devices/ports.py port definitions.

Each test verifies the protocol's expected method signatures by
constructing a stub implementation and checking isinstance() against
the protocol.
"""

from typing import Any

import pytest


@pytest.mark.unit
def test_node_registry_port_exists():
    """NodeRegistryPort is defined in src.core.devices.ports."""
    from src.core.devices.ports import NodeRegistryPort

    assert NodeRegistryPort is not None


@pytest.mark.unit
def test_node_registry_port_satisfied_by_minimal_impl():
    """A minimal stub satisfies NodeRegistryPort structurally."""
    from src.core.devices.ports import NodeRegistryPort

    class MinimalRegistry:
        def get(self, device_id: str) -> Any:
            return None

        def get_or_create(self, device_id: str) -> Any:
            return object()

        def all(self) -> list:
            return []

        def node_for_mac(self, mac: str) -> Any:
            return None

        def get_feature_data_snapshot(self, device_id: str) -> dict:
            return {}

    assert isinstance(MinimalRegistry(), NodeRegistryPort)
