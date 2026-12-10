# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for AlarmRegistry."""

import pytest

from src.core.alarms.use_cases.alarm_manager import AlarmManager, AlarmRegistry, AlarmState


@pytest.mark.unit
class TestAlarmRegistry:
    """Tests for AlarmRegistry per-node manager lookup."""

    def test_get_returns_none_for_unknown(self) -> None:
        registry = AlarmRegistry()
        assert registry.get("unknown") is None

    def test_get_or_create_creates_on_first_access(self) -> None:
        registry = AlarmRegistry()
        mgr = registry.get_or_create("node-001")
        assert mgr is not None
        assert isinstance(mgr, AlarmManager)

    def test_get_or_create_returns_same_instance(self) -> None:
        registry = AlarmRegistry()
        mgr1 = registry.get_or_create("node-001")
        mgr2 = registry.get_or_create("node-001")
        assert mgr1 is mgr2

    def test_register_stores_existing_alarm_manager(self) -> None:
        registry = AlarmRegistry()
        mgr = AlarmManager(history_duration_hours=24)
        registry.register("node-002", mgr)
        assert registry.get("node-002") is mgr

    def test_remove_returns_true_for_existing(self) -> None:
        registry = AlarmRegistry()
        registry.get_or_create("node-001")
        assert registry.remove("node-001") is True
        assert registry.get("node-001") is None

    def test_remove_returns_false_for_unknown(self) -> None:
        registry = AlarmRegistry()
        assert registry.remove("nonexistent") is False

    def test_count_active_alarms_aggregates(self) -> None:
        registry = AlarmRegistry()
        mgr1 = registry.get_or_create("node-001")
        mgr2 = registry.get_or_create("node-002")

        # Add active alarms directly to each manager
        alarm1 = AlarmState(node_id="node-001", alarm_id=0, causality="threshold", feature_set="envsns")
        alarm2 = AlarmState(node_id="node-001", alarm_id=1, causality="threshold", feature_set="envsns")
        alarm3 = AlarmState(node_id="node-002", alarm_id=0, causality="rate", feature_set="envsns")

        mgr1._add_active_alarm(alarm1)
        mgr1._add_active_alarm(alarm2)
        mgr2._add_active_alarm(alarm3)

        assert registry.count_active_alarms() == 3

    def test_get_alarm_counts_returns_zeros_for_unknown(self) -> None:
        registry = AlarmRegistry()
        counts = registry.get_alarm_counts("nonexistent")
        assert counts == {
            "active_unacknowledged": 0,
            "active_acknowledged": 0,
            "rtn": 0,
            "total": 0,
            "annunciated": 0,
        }
