# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for asset_tag_handler.

Verifies the factory produces a callable and the handler:
- is a no-op when result.raw_data is None (offline poll)
- is a no-op when the node has no tagctl feature data
- forwards the tagctl payload to AssetTagRegistry.ingest when present
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry
from src.core.devices.node_domain import NodeRegistry
from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.devices.use_cases.handlers.asset_tag_handler import make_asset_tag_handler
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


def _make_poll_result(device_id: str, *, raw_data: dict | None = None) -> PollResult:
    return PollResult(
        device_id=device_id,
        success=raw_data is not None,
        raw_data=raw_data,
        reason=None if raw_data is not None else "timeout",
        connectivity=ConnectivityInfo(
            status="online" if raw_data is not None else "offline",
            poll_count=1,
            response_count=1 if raw_data is not None else 0,
            failed_polls=0,
            last_seen=1000.0,
            uri=None,
        ),
    )


class TestMakeAssetTagHandler:
    def test_returns_callable(self) -> None:
        handler = make_asset_tag_handler(
            registry=AssetTagRegistry(),
            node_registry=NodeRegistry(),
        )
        assert callable(handler)

    def test_noop_when_raw_data_is_none(self) -> None:
        registry = MagicMock()
        node_registry = NodeRegistry()
        device_id = "AA:BB:CC:DD:EE:01"
        node_registry.get_or_create(device_id).merge_feature_data(
            "tagctl",
            {"tag_count": 1, "tag_mac": [0x01], "tag_rssi": [-55.0]},
        )

        handler = make_asset_tag_handler(registry, node_registry)
        handler(MagicMock(), _make_poll_result(device_id, raw_data=None))

        registry.ingest.assert_not_called()

    def test_noop_when_node_has_no_tagctl_feature(self) -> None:
        registry = MagicMock()
        node_registry = NodeRegistry()
        device_id = "AA:BB:CC:DD:EE:02"
        node_registry.get_or_create(device_id).merge_feature_data(NODE_SET, {"uptime": 10})

        handler = make_asset_tag_handler(registry, node_registry)
        handler(MagicMock(), _make_poll_result(device_id, raw_data={NODE_SET: {"uptime": 10}}))

        registry.ingest.assert_not_called()

    def test_forwards_tagctl_payload_to_registry(self) -> None:
        registry = MagicMock()
        node_registry = NodeRegistry()
        device_id = "AA:BB:CC:DD:EE:03"
        tagctl_data = {
            "tag_count": 1,
            "tag_mac": [0x001122334455],
            "tag_rssi": [-55.0],
        }
        node_registry.get_or_create(device_id).merge_feature_data("tagctl", tagctl_data)

        handler = make_asset_tag_handler(registry, node_registry)
        handler(MagicMock(), _make_poll_result(device_id, raw_data={"tagctl": tagctl_data}))

        registry.ingest.assert_called_once()
        call_args = registry.ingest.call_args
        assert call_args.args[0] == device_id
        assert call_args.args[1] == tagctl_data
        # call_args.args[2] is the timestamp from clock.now()
