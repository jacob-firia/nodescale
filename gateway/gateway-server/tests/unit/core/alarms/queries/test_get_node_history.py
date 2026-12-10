# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A node's history answers with its archived alarms, whatever their fields."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from src.core.alarms.entities.alarm_state import AlarmState
from src.core.alarms.use_cases.alarm_manager import AlarmConfigCache, AlarmRegistry
from src.core.alarms.use_cases.queries.get_node_history import get_node_history

STARTED = datetime(2026, 6, 9, 18, 0, 0, tzinfo=UTC)


class _NoTrends:
    def get_reports(self, device_id: str, max_count: int = 50) -> list[Any]:
        return []


def _registry_with_an_archived_alarm() -> AlarmRegistry:
    registry = AlarmRegistry(history_duration_hours=24, config_cache=AlarmConfigCache())
    mgr = registry.get_or_create("node-1")
    alarm = AlarmState(
        node_id="node-1",
        alarm_id=0,
        causality="threshold",
        feature_set="envsns",
        alarm_type="high_temperature",
        message="Air over temp",
        started_at=STARTED,
        current_value=68.0,
        threshold_trip=60.0,
        threshold_rtn=55.0,
    )
    mgr.active_alarms[("node-1", "envsns", 0)] = alarm
    mgr.alarms_by_id[alarm.id] = alarm
    alarm.returned_to_normal = True
    alarm.rtn_at = STARTED + timedelta(minutes=5)
    assert mgr.acknowledge_alarm_by_id("node-1", alarm.id, "pat")
    return registry


def test_an_acknowledged_alarm_is_in_the_history_with_its_times_as_text() -> None:
    answer = get_node_history("AA:00", "node-1", _registry_with_an_archived_alarm(), _NoTrends())

    assert answer.reports == []
    [archived] = answer.alarm_history
    assert archived["alarm_type"] == "high_temperature"
    assert archived["started_at"] == STARTED.isoformat()
    assert archived["rtn_at"] == (STARTED + timedelta(minutes=5)).isoformat()
    assert archived["duration_seconds"] == 300.0
    json.dumps(answer.model_dump(mode="json"))


def test_a_node_with_no_alarm_manager_has_no_alarm_history() -> None:
    registry = AlarmRegistry(history_duration_hours=24, config_cache=AlarmConfigCache())
    assert get_node_history("AA:00", "node-2", registry, _NoTrends()).alarm_history == []
