# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for alarm list sorting with camelCase field names."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
from src.core.alarms.use_cases.queries.get_alarms import get_alarms
from src.core.devices.enums import AlarmType
from src.core.devices.node_domain import NodeRegistry
from src.core.shared.pagination import PageParams
from src.mesh.features_desc import NODE_SET


def _record(alarm_id: str, alarm_type: AlarmType, started_at: datetime) -> dict[str, Any]:
    """A live alarm record as the merged history yields it."""
    return {
        "id": alarm_id,
        "alarm_id": 0,
        "alarm_type": alarm_type.value,
        "started_at": started_at,
        "returned_to_normal": False,
        "acknowledged": False,
    }


def _make_config(wp_id: Any, name: Any = None, device_id: Any = None) -> Any:
    """Create a mock NodeConfig."""
    cfg = MagicMock()
    cfg.node_id = wp_id
    cfg.name = name or f"Device-{wp_id}"
    cfg.device_id = device_id or f"mac-{wp_id}"
    return cfg


def _make_node_registry(configs: list[Any]) -> NodeRegistry:
    """Create a NodeRegistry with alarming nodes for the given configs."""
    registry = NodeRegistry()
    for cfg in configs:
        node = registry.get_or_create(cfg.device_id)
        node.update_connectivity(
            status="online",
            poll_count=1,
            response_count=1,
            failed_polls=0,
            last_seen=1.0,
            uri=None,
        )
        node.merge_feature_data(NODE_SET, {"uptime": 100})
        node.merge_feature_data("envsns", {"air_temp": 25.0})
    return registry


@pytest.mark.unit
@patch("src.core.alarms.use_cases.queries.get_alarms.merged_alarm_records")
def test_sort_by_type(mock_history: Any) -> Any:
    """Sort by 'type' should order alarms alphabetically by alarm type value."""
    now = datetime.now(UTC)

    cfg1 = _make_config("W1", name="Device-1")
    cfg2 = _make_config("W2", name="Device-2")

    node_registry = _make_node_registry([cfg1, cfg2])

    registry = AlarmRegistry()
    mgr1 = MagicMock()
    mgr1.config_cache = None
    mgr2 = MagicMock()
    mgr2.config_cache = None
    registry.register("W1", mgr1)
    registry.register("W2", mgr2)

    # Each node has one alarm
    alarm_dict_1 = _record("a1", AlarmType.SENSOR_FAILURE, now)
    alarm_dict_2 = _record("a2", AlarmType.HIGH_TEMP, now)

    mock_history.side_effect = lambda mgr: {
        id(mgr1): [(alarm_dict_1, False)],
        id(mgr2): [(alarm_dict_2, False)],
    }[id(mgr)]

    mock_store = MagicMock()

    get_alarms_mod = "src.core.alarms.use_cases.queries.get_alarms"
    with patch(f"{get_alarms_mod}.get_all_configs", return_value=[cfg1, cfg2]):
        result = get_alarms(
            store=mock_store,
            alarm_registry=registry,
            config_cache=None,
            node_registry=node_registry,
            params=PageParams(page=1, page_size=50, sort="type", order="asc"),
            status=None,
            node_id=None,
        )

    types = [a.type.value for a in result.items]
    assert types == [
        "high_temperature",
        "sensor_failure",
    ], f"Expected alphabetical type sort asc, got {types}"


@pytest.mark.unit
@patch("src.core.alarms.use_cases.queries.get_alarms.merged_alarm_records")
def test_sort_by_node_name(mock_history: Any) -> Any:
    """Sort by 'nodeName' should order alarms by device name using natural sort."""
    now = datetime.now(UTC)

    cfg1 = _make_config("W1", name="Zebra-Sensor")
    cfg2 = _make_config("W2", name="Alpha-Sensor")

    node_registry = _make_node_registry([cfg1, cfg2])

    registry = AlarmRegistry()
    mgr1 = MagicMock()
    mgr1.config_cache = None
    mgr2 = MagicMock()
    mgr2.config_cache = None
    registry.register("W1", mgr1)
    registry.register("W2", mgr2)

    alarm_dict_1 = _record("a-W1", AlarmType.HIGH_TEMP, now)
    alarm_dict_2 = _record("a-W2", AlarmType.HIGH_TEMP, now)

    mock_history.side_effect = lambda mgr: {
        id(mgr1): [(alarm_dict_1, False)],
        id(mgr2): [(alarm_dict_2, False)],
    }[id(mgr)]

    mock_store = MagicMock()

    with patch("src.core.alarms.use_cases.queries.get_alarms.get_all_configs", return_value=[cfg1, cfg2]):
        result = get_alarms(
            store=mock_store,
            alarm_registry=registry,
            config_cache=None,
            node_registry=node_registry,
            params=PageParams(page=1, page_size=50, sort="nodeName", order="asc"),
            status=None,
            node_id=None,
        )

    names = [a.node_name for a in result.items]
    assert names == [
        "Alpha-Sensor",
        "Zebra-Sensor",
    ], f"Expected alphabetical name sort asc, got {names}"


@pytest.mark.unit
@patch("src.core.alarms.use_cases.queries.get_alarms.merged_alarm_records")
def test_sort_by_type_desc(mock_history: Any) -> Any:
    """Sort by 'type' desc should reverse the order."""
    now = datetime.now(UTC)

    cfg1 = _make_config("W1", name="Device-1")
    cfg2 = _make_config("W2", name="Device-2")

    node_registry = _make_node_registry([cfg1, cfg2])

    registry = AlarmRegistry()
    mgr1 = MagicMock()
    mgr1.config_cache = None
    mgr2 = MagicMock()
    mgr2.config_cache = None
    registry.register("W1", mgr1)
    registry.register("W2", mgr2)

    alarm_dict_1 = _record("a1", AlarmType.SENSOR_FAILURE, now)
    alarm_dict_2 = _record("a2", AlarmType.HIGH_TEMP, now)

    mock_history.side_effect = lambda mgr: {
        id(mgr1): [(alarm_dict_1, False)],
        id(mgr2): [(alarm_dict_2, False)],
    }[id(mgr)]

    mock_store = MagicMock()

    with patch("src.core.alarms.use_cases.queries.get_alarms.get_all_configs", return_value=[cfg1, cfg2]):
        result = get_alarms(
            store=mock_store,
            alarm_registry=registry,
            config_cache=None,
            node_registry=node_registry,
            params=PageParams(page=1, page_size=50, sort="type", order="desc"),
            status=None,
            node_id=None,
        )

    types = [a.type.value for a in result.items]
    assert types == [
        "sensor_failure",
        "high_temperature",
    ], f"Expected reverse type sort, got {types}"
