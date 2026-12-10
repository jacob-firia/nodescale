# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for commission/decommission use cases."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.core.commissioning.use_cases.commands.commission_device import (
    bulk_delete_offline,
    decommission_device,
)
from src.core.devices.exceptions import NodeNotFoundError
from src.core.devices.node_domain import NodeRegistry
from src.core.devices.records import NodeConfig
from src.infrastructure.store.store import Store


def _make_store() -> Store:
    """Create a Store with NodeConfig registered."""
    store = Store()
    store.register(NodeConfig)
    return store


def _make_config(
    node_id: str = "node-1",
    device_id: str = "aa:bb:cc:dd:ee:ff",
    name: str = "Device 1",
) -> NodeConfig:
    return NodeConfig(
        node_id=node_id,
        device_id=device_id,
        name=name,
    )


# ---------------------------------------------------------------------------
# decommission_device
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDecommissionDevice:
    def test_calls_service_alarm_registry_and_store(self) -> None:
        """decommission_device calls service, alarm_registry.remove, and removes from Store."""
        store = _make_store()
        config = _make_config()
        store.put(NodeConfig, config.node_id, config)

        service = MagicMock()
        alarm_registry = MagicMock()

        decommission_device(store, service, alarm_registry, "node-1")

        service.decommission_node.assert_called_once_with("node-1")
        alarm_registry.remove.assert_called_once_with("node-1")
        assert store.get(NodeConfig, "node-1") is None

    def test_raises_404_for_unknown_node(self) -> None:
        """decommission_device raises 404 when node not in Store."""
        store = _make_store()
        service = MagicMock()
        alarm_registry = MagicMock()

        with pytest.raises(NodeNotFoundError, match="not found"):
            decommission_device(store, service, alarm_registry, "nonexistent")

        service.decommission_node.assert_not_called()
        alarm_registry.remove.assert_not_called()

    def test_suppresses_db_not_found(self) -> None:
        """decommission_device continues if DB record already gone."""
        store = _make_store()
        config = _make_config()
        store.put(NodeConfig, config.node_id, config)

        service = MagicMock()
        service.decommission_node.side_effect = NodeNotFoundError("node-1")
        alarm_registry = MagicMock()

        # Should not raise
        decommission_device(store, service, alarm_registry, "node-1")

        alarm_registry.remove.assert_called_once_with("node-1")
        assert store.get(NodeConfig, "node-1") is None


# ---------------------------------------------------------------------------
# bulk_delete_offline
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestBulkDeleteOffline:
    def test_deletes_offline_devices_only(self) -> None:
        """bulk_delete_offline deletes offline devices but keeps online ones."""
        store = _make_store()
        node_registry = NodeRegistry()

        # Online device
        cfg_online = _make_config(node_id="wp-online", device_id="11:22:33:44:55:66")
        store.put(NodeConfig, cfg_online.node_id, cfg_online)
        n_online = node_registry.get_or_create(cfg_online.device_id)
        n_online.update_connectivity(
            status="online", poll_count=1, response_count=1, failed_polls=0, last_seen=1.0, uri=None
        )

        # Offline device
        cfg_offline = _make_config(node_id="wp-offline", device_id="aa:bb:cc:dd:ee:ff")
        store.put(NodeConfig, cfg_offline.node_id, cfg_offline)
        n_offline = node_registry.get_or_create(cfg_offline.device_id)
        n_offline.update_connectivity(
            status="offline", poll_count=1, response_count=0, failed_polls=3, last_seen=None, uri=None
        )

        # Device with no node in registry (treated as offline)
        cfg_no_data = _make_config(node_id="wp-nodata", device_id="ff:ee:dd:cc:bb:aa")
        store.put(NodeConfig, cfg_no_data.node_id, cfg_no_data)

        service = MagicMock()
        alarm_registry = MagicMock()

        count = bulk_delete_offline(
            store,
            service,
            alarm_registry,
            MagicMock(),  # device_registry
            MagicMock(),  # alarm_config_cache
            MagicMock(),  # temp_trends_registry
            MagicMock(),  # device_event_log
            MagicMock(),  # view_model_cache
            MagicMock(),  # mesh_service
            MagicMock(),  # rollout_membership
            node_registry,
        )

        assert count == 2
        # Online device still in Store
        assert store.get(NodeConfig, "wp-online") is not None
        # Offline devices removed
        assert store.get(NodeConfig, "wp-offline") is None
        assert store.get(NodeConfig, "wp-nodata") is None

    def test_returns_zero_when_all_online(self) -> None:
        """bulk_delete_offline returns 0 when every device is online."""
        store = _make_store()
        node_registry = NodeRegistry()

        cfg = _make_config(node_id="node-1", device_id="11:22:33:44:55:66")
        store.put(NodeConfig, cfg.node_id, cfg)
        n = node_registry.get_or_create(cfg.device_id)
        n.update_connectivity(status="online", poll_count=1, response_count=1, failed_polls=0, last_seen=1.0, uri=None)

        service = MagicMock()
        alarm_registry = MagicMock()

        count = bulk_delete_offline(
            store,
            service,
            alarm_registry,
            MagicMock(),  # device_registry
            MagicMock(),  # alarm_config_cache
            MagicMock(),  # temp_trends_registry
            MagicMock(),  # device_event_log
            MagicMock(),  # view_model_cache
            MagicMock(),  # mesh_service
            MagicMock(),  # rollout_membership
            node_registry,
        )

        assert count == 0
        assert store.get(NodeConfig, "node-1") is not None

    def test_returns_zero_when_no_devices(self) -> None:
        """bulk_delete_offline returns 0 when Store is empty."""
        store = _make_store()
        node_registry = NodeRegistry()
        service = MagicMock()
        alarm_registry = MagicMock()

        count = bulk_delete_offline(
            store,
            service,
            alarm_registry,
            MagicMock(),  # device_registry
            MagicMock(),  # alarm_config_cache
            MagicMock(),  # temp_trends_registry
            MagicMock(),  # device_event_log
            MagicMock(),  # view_model_cache
            MagicMock(),  # mesh_service
            MagicMock(),  # rollout_membership
            node_registry,
        )
        assert count == 0
