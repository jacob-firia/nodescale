# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for commissioning router."""

from datetime import UTC, datetime

from src.core.commissioning.use_cases.schemas.commissioning_schemas import (
    CommissioningRequest,
    DiscoveredNode,
)
from src.core.devices.schemas.base import NodeLocation


class TestCommissioningSchemas:
    """Test commissioning schema validation."""

    def test_discovered_node_schema(self) -> None:
        """DiscoveredNode accepts valid data."""
        node = DiscoveredNode(
            mac_address="AA:BB:CC:DD:EE:FF",
            ip_address="192.168.1.100",
            port=5683,
            last_seen=datetime.now(UTC),
        )

        assert node.mac_address == "AA:BB:CC:DD:EE:FF"

    def test_commissioning_request_schema(self) -> None:
        """CommissioningRequest accepts valid data."""
        request = CommissioningRequest(
            mac_address="AA:BB:CC:DD:EE:FF",
            node_id="node-001",
            name="Test Node",
            location=NodeLocation(building="Main", floor="1"),
        )

        assert request.node_id == "node-001"
        assert request.location.building == "Main"
