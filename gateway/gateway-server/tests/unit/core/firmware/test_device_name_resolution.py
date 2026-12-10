# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the device-name resolution helpers in rollout_api_methods.

These cover the small pure helpers — the path that
turns a ``node_id`` (e.g. ``node-...``) into a canonical display
name via ``NodeConfig.name``, with safe fallbacks at every step.
"""

from typing import Any
from unittest.mock import Mock

from src.core.devices.records import NodeConfig
from src.core.firmware.use_cases.rollout_api_methods import (
    _build_device_dict,
    _resolve_device_name,
)


def _store_returning(cfg: NodeConfig | None) -> Any:
    """Build a mock store whose .get returns the given config (or None)."""
    store = Mock()
    store.get = Mock(return_value=cfg)
    return store


class TestResolveDeviceName:
    def test_returns_node_id_when_store_is_none(self) -> None:
        assert _resolve_device_name(None, "node-abc") == "node-abc"

    def test_returns_canonical_name_when_set(self) -> None:
        cfg = NodeConfig(
            node_id="node-abc",
            device_id="00:00:5E:EF:10:00:00:01",
            name="ENV-Lab2",
        )
        store = _store_returning(cfg)
        assert _resolve_device_name(store, "node-abc") == "ENV-Lab2"

    def test_falls_back_to_node_id_when_name_empty(self) -> None:
        # Auto-commissioned devices may have an empty name string until a
        # human renames them; the resolver should fall back gracefully.
        cfg = NodeConfig(
            node_id="node-abc",
            device_id="dev-abc",
            name="",
        )
        store = _store_returning(cfg)
        assert _resolve_device_name(store, "node-abc") == "node-abc"

    def test_falls_back_to_node_id_when_config_missing(self) -> None:
        # A rollout could carry a node_id that's been decommissioned
        # since the rollout was created. Don't crash; show the ID.
        store = _store_returning(None)
        assert _resolve_device_name(store, "node-abc") == "node-abc"


class TestBuildDeviceDict:
    def test_includes_resolved_name_alongside_node_id(self) -> None:
        cfg = NodeConfig(
            node_id="node-abc",
            device_id="dev-abc",
            name="ENV-Lab2",
        )
        store = _store_returning(cfg)

        device = Mock()
        device.node_id = "node-abc"
        device.stage_number = 0
        device.overall_status = Mock(value="in_progress")
        device.overall_progress = 42.0
        device.processors = {}

        result = _build_device_dict(device, store)

        assert result["node_id"] == "node-abc"
        assert result["name"] == "ENV-Lab2"
        assert result["stage_number"] == 0
        assert result["overall_status"] == "in_progress"
        assert result["overall_progress"] == 42.0
        assert result["processors"] == {}

    def test_falls_back_to_node_id_when_no_config(self) -> None:
        store = _store_returning(None)

        device = Mock()
        device.node_id = "node-orphan"
        device.stage_number = 0
        device.overall_status = Mock(value="pending")
        device.overall_progress = 0.0
        device.processors = {}

        result = _build_device_dict(device, store)

        assert result["node_id"] == "node-orphan"
        assert result["name"] == "node-orphan"
