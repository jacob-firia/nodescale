# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for alarm history merge helpers."""

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.alarms.use_cases.alarm_domain import merged_alarm_records
from src.core.alarms.use_cases.alarm_manager import get_merged_alarm_history
from src.core.shared.ring_buffer import RingBuffer

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _mock_alarm(node_id: Any = "node-1", alarm_id: Any = 0, started_at: Any = 100) -> Any:
    """Create a mock active alarm with a to_dict() method."""
    alarm = MagicMock()
    alarm.to_dict.return_value = {
        "node_id": node_id,
        "alarm_id": alarm_id,
        "started_at": started_at,
        "returned_to_normal": False,
    }
    return alarm


def _mock_manager(active: Any = None, history: Any = None) -> Any:
    """Create a mock AlarmManager with active_alarms and alarm_history.

    Uses a RingBuffer for alarm_history to match the real AlarmManager.
    """
    manager = MagicMock()
    active = active or {}
    history_items = history or []
    manager.active_alarms = active
    buf: RingBuffer[Any] = RingBuffer(200)
    for item in history_items:
        buf.append(item)
    manager.alarm_history = buf
    return manager


# ---------------------------------------------------------------------------
# TestGetMergedAlarmHistory
# ---------------------------------------------------------------------------


class TestGetMergedAlarmHistory:
    """Tests for get_merged_alarm_history()."""

    def test_empty_manager_returns_empty_list(self) -> None:
        manager = _mock_manager()
        result = get_merged_alarm_history(manager)
        assert result == []

    def test_active_alarms_converted_via_to_dict(self) -> None:
        alarm = _mock_alarm(started_at=200)
        manager = _mock_manager(active={"node-1:0": alarm})
        result = get_merged_alarm_history(manager)
        assert len(result) == 1
        alarm.to_dict.assert_called_once()
        assert result[0]["started_at"] == 200
        assert result[0]["returned_to_normal"] is False

    def test_archived_alarms_get_returned_to_normal_flag(self) -> None:
        archived = {"node_id": "node-1", "alarm_id": 1, "started_at": 100}
        manager = _mock_manager(history=[archived])
        result = get_merged_alarm_history(manager)
        assert len(result) == 1
        assert result[0]["returned_to_normal"] is True

    def test_archived_does_not_mutate_original(self) -> None:
        archived = {"node_id": "node-1", "alarm_id": 1, "started_at": 100}
        manager = _mock_manager(history=[archived])
        get_merged_alarm_history(manager)
        assert "returned_to_normal" not in archived

    def test_sorted_by_started_at_descending(self) -> None:
        alarm_early = _mock_alarm(started_at=100)
        alarm_late = _mock_alarm(started_at=300)
        manager = _mock_manager(
            active={"a": alarm_early, "b": alarm_late},
        )
        result = get_merged_alarm_history(manager)
        assert result[0]["started_at"] == 300
        assert result[1]["started_at"] == 100

    def test_mixed_active_and_archived_sorted_correctly(self) -> None:
        active = _mock_alarm(started_at=200)
        archived_old = {"node_id": "node-1", "alarm_id": 2, "started_at": 50}
        archived_new = {"node_id": "node-1", "alarm_id": 3, "started_at": 500}
        manager = _mock_manager(
            active={"x": active},
            history=[archived_old, archived_new],
        )
        result = get_merged_alarm_history(manager)
        assert len(result) == 3
        assert result[0]["started_at"] == 500
        assert result[0]["returned_to_normal"] is True
        assert result[1]["started_at"] == 200
        assert result[1]["returned_to_normal"] is False
        assert result[2]["started_at"] == 50
        assert result[2]["returned_to_normal"] is True

    def test_missing_started_at_treated_as_zero(self) -> None:
        alarm = MagicMock()
        alarm.to_dict.return_value = {"node_id": "node-1", "alarm_id": 0}
        archived = {"node_id": "node-1", "alarm_id": 1, "started_at": 100}
        manager = _mock_manager(active={"a": alarm}, history=[archived])
        result = get_merged_alarm_history(manager)
        # archived (started_at=100) should come first, active (no started_at → 0) second
        assert result[0]["started_at"] == 100
        assert result[1].get("started_at") is None

    def test_multiple_active_alarms(self) -> None:
        a1 = _mock_alarm(alarm_id=0, started_at=100)
        a2 = _mock_alarm(alarm_id=1, started_at=200)
        a3 = _mock_alarm(alarm_id=2, started_at=150)
        manager = _mock_manager(active={"a": a1, "b": a2, "c": a3})
        result = get_merged_alarm_history(manager)
        assert len(result) == 3
        assert [r["started_at"] for r in result] == [200, 150, 100]


class TestMergedAlarmRecords:
    """Tests for merged_alarm_records(), the copy-free form of the merge."""

    def test_same_order_as_the_merged_history_including_ties(self) -> None:
        active = {"a": _mock_alarm(alarm_id=0, started_at=200), "b": _mock_alarm(alarm_id=1, started_at=100)}
        history = [
            {"alarm_id": 2, "started_at": 200},
            {"alarm_id": 3, "started_at": 100},
            {"alarm_id": 4, "started_at": 300},
        ]
        manager = _mock_manager(active=active, history=history)

        records = merged_alarm_records(manager)

        assert [r["alarm_id"] for r, _ in records] == [r["alarm_id"] for r in get_merged_alarm_history(manager)]
        assert [archived for _, archived in records] == [True, False, True, False, True]

    def test_archived_records_are_the_stored_dicts(self) -> None:
        archived = {"node_id": "node-1", "alarm_id": 1, "started_at": 100}
        manager = _mock_manager(history=[archived])

        [(record, is_archived)] = merged_alarm_records(manager)

        assert record is archived
        assert is_archived is True
        assert "returned_to_normal" not in archived
