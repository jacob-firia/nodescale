# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Thin-handler tests for event_log_handler.

Verifies the factory produces a callable and the handler:
- is a no-op when the device ID is not in the registry
- records a diff when the node exists and has feature data
- is a no-op when the node exists but has no feature data
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.core.devices.node_domain import NodeRegistry
from src.core.devices.use_cases.handlers.event_log_handler import make_event_log_handler
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


class TestMakeEventLogHandler:
    def test_returns_callable(self) -> None:
        event_log = MagicMock()
        registry = NodeRegistry()
        handler = make_event_log_handler(event_log, registry)
        assert callable(handler)

    def test_noop_when_node_not_in_registry(self) -> None:
        event_log = MagicMock()
        registry = NodeRegistry()
        result = MagicMock()
        result.device_id = "AA:BB:CC:DD:EE:01"

        handler = make_event_log_handler(event_log, registry)
        handler(MagicMock(), result)

        event_log.record_diff.assert_not_called()

    def test_records_diff_when_node_has_feature_data(self) -> None:
        event_log = MagicMock()
        registry = NodeRegistry()
        device_id = "AA:BB:CC:DD:EE:01"
        node = registry.get_or_create(device_id)
        node.merge_feature_data(NODE_SET, {"uptime": 100})

        result = MagicMock()
        result.device_id = device_id

        handler = make_event_log_handler(event_log, registry)
        handler(MagicMock(), result)

        event_log.record_diff.assert_called_once_with(device_id, {NODE_SET: {"uptime": 100}})

    def test_noop_when_node_has_no_feature_data(self) -> None:
        event_log = MagicMock()
        registry = NodeRegistry()
        device_id = "AA:BB:CC:DD:EE:01"
        # Create node but add no feature data
        registry.get_or_create(device_id)

        result = MagicMock()
        result.device_id = device_id

        handler = make_event_log_handler(event_log, registry)
        handler(MagicMock(), result)

        event_log.record_diff.assert_not_called()
