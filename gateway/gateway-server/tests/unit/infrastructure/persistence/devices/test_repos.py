# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for node repos."""

import pytest

from src.core.devices.node_queries import get_all_configs, get_config, get_config_by_device_id
from src.infrastructure.store import NodeConfig, Store

pytestmark = pytest.mark.unit


@pytest.fixture
def store() -> Store:
    s = Store()
    s.register(NodeConfig, persistent=True)
    return s


@pytest.fixture
def populated_store(store: Store) -> Store:
    store.put(
        NodeConfig,
        "node-001",
        NodeConfig(
            node_id="node-001",
            device_id="AA:BB:CC:DD:EE:01",
            name="Row 1",
        ),
    )
    store.put(
        NodeConfig,
        "node-002",
        NodeConfig(
            node_id="node-002",
            device_id="AA:BB:CC:DD:EE:02",
            name="JBox 1",
        ),
    )
    return store


class TestGetConfig:
    def test_returns_config_when_exists(self, populated_store: Store) -> None:
        result = get_config(populated_store, "node-001")
        assert result is not None
        assert result.node_id == "node-001"

    def test_returns_none_when_missing(self, populated_store: Store) -> None:
        result = get_config(populated_store, "node-999")
        assert result is None


class TestGetAllConfigs:
    def test_returns_all_configs(self, populated_store: Store) -> None:
        results = get_all_configs(populated_store)
        assert len(results) == 2
        ids = {r.node_id for r in results}
        assert ids == {"node-001", "node-002"}


class TestGetConfigByDeviceId:
    def test_finds_config_by_mac(self, populated_store: Store) -> None:
        result = get_config_by_device_id(populated_store, "AA:BB:CC:DD:EE:02")
        assert result is not None
        assert result.node_id == "node-002"

    def test_returns_none_when_no_match(self, populated_store: Store) -> None:
        result = get_config_by_device_id(populated_store, "00:00:00:00:00:00")
        assert result is None
