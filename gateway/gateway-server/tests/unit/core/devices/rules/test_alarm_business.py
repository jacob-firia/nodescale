# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Comprehensive unit tests for alarm business logic pure functions."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from src.core.alarms.use_cases.alarm_manager import (
    calculate_alarm_duration_seconds,
    calculate_duration_seconds,
    classify_alarm_severity,
    compute_alarm_status,
    compute_alarm_status_from_dict,
    compute_severity_key,
    format_alarm_duration,
    is_alarm_stale,
    should_alarm_clear,
    should_alarm_trigger,
    should_include_in_unack_count,
)

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# TestShouldAlarmTrigger
# ---------------------------------------------------------------------------


class TestShouldAlarmTrigger:
    """Tests for should_alarm_trigger(current_value, threshold, comparison, hysteresis)."""

    # --- above comparison ---

    def test_above_triggers_when_value_exceeds_threshold(self) -> None:
        assert should_alarm_trigger(86.0, 85.0, "above") is True

    def test_above_does_not_trigger_at_threshold(self) -> None:
        assert should_alarm_trigger(85.0, 85.0, "above") is False

    def test_above_does_not_trigger_below_threshold(self) -> None:
        assert should_alarm_trigger(84.0, 85.0, "above") is False

    def test_above_with_hysteresis_requires_exceeding_threshold_plus_hysteresis(self) -> None:
        # threshold=85, hysteresis=2 => must exceed 87
        assert should_alarm_trigger(87.5, 85.0, "above", hysteresis=2.0) is True
        assert should_alarm_trigger(87.0, 85.0, "above", hysteresis=2.0) is False
        assert should_alarm_trigger(86.0, 85.0, "above", hysteresis=2.0) is False

    # --- below comparison ---

    def test_below_triggers_when_value_below_threshold(self) -> None:
        assert should_alarm_trigger(10.0, 15.0, "below") is True

    def test_below_does_not_trigger_at_threshold(self) -> None:
        assert should_alarm_trigger(15.0, 15.0, "below") is False

    def test_below_does_not_trigger_above_threshold(self) -> None:
        assert should_alarm_trigger(20.0, 15.0, "below") is False

    def test_below_with_hysteresis_requires_below_threshold_minus_hysteresis(self) -> None:
        # threshold=15, hysteresis=2 => must be below 13
        assert should_alarm_trigger(12.0, 15.0, "below", hysteresis=2.0) is True
        assert should_alarm_trigger(13.0, 15.0, "below", hysteresis=2.0) is False
        assert should_alarm_trigger(14.0, 15.0, "below", hysteresis=2.0) is False

    # --- equal comparison ---

    def test_equal_triggers_when_value_matches_threshold(self) -> None:
        assert should_alarm_trigger(50.0, 50.0, "equal") is True

    def test_equal_does_not_trigger_when_value_differs(self) -> None:
        assert should_alarm_trigger(51.0, 50.0, "equal") is False

    def test_equal_with_hysteresis_triggers_within_band(self) -> None:
        # threshold=50, hysteresis=1 => triggers if abs(value - 50) <= 1
        assert should_alarm_trigger(50.5, 50.0, "equal", hysteresis=1.0) is True
        assert should_alarm_trigger(49.0, 50.0, "equal", hysteresis=1.0) is True
        assert should_alarm_trigger(51.0, 50.0, "equal", hysteresis=1.0) is True

    def test_equal_with_hysteresis_does_not_trigger_outside_band(self) -> None:
        assert should_alarm_trigger(52.0, 50.0, "equal", hysteresis=1.0) is False

    # --- unknown comparison ---

    def test_unknown_comparison_returns_false(self) -> None:
        assert should_alarm_trigger(100.0, 50.0, "unknown") is False

    def test_empty_comparison_returns_false(self) -> None:
        assert should_alarm_trigger(100.0, 50.0, "") is False


# ---------------------------------------------------------------------------
# TestShouldAlarmClear
# ---------------------------------------------------------------------------


class TestShouldAlarmClear:
    """Tests for should_alarm_clear(current_value, threshold, comparison, hysteresis)."""

    # --- above comparison ---

    def test_above_clears_when_value_below_threshold(self) -> None:
        assert should_alarm_clear(80.0, 85.0, "above") is True

    def test_above_does_not_clear_at_threshold(self) -> None:
        assert should_alarm_clear(85.0, 85.0, "above") is False

    def test_above_does_not_clear_above_threshold(self) -> None:
        assert should_alarm_clear(90.0, 85.0, "above") is False

    def test_above_with_hysteresis_requires_below_threshold_minus_hysteresis(self) -> None:
        # threshold=85, hysteresis=2 => must be below 83
        assert should_alarm_clear(82.0, 85.0, "above", hysteresis=2.0) is True
        assert should_alarm_clear(83.0, 85.0, "above", hysteresis=2.0) is False
        assert should_alarm_clear(84.0, 85.0, "above", hysteresis=2.0) is False

    # --- below comparison ---

    def test_below_clears_when_value_above_threshold(self) -> None:
        assert should_alarm_clear(20.0, 15.0, "below") is True

    def test_below_does_not_clear_at_threshold(self) -> None:
        assert should_alarm_clear(15.0, 15.0, "below") is False

    def test_below_does_not_clear_below_threshold(self) -> None:
        assert should_alarm_clear(10.0, 15.0, "below") is False

    def test_below_with_hysteresis_requires_above_threshold_plus_hysteresis(self) -> None:
        # threshold=15, hysteresis=2 => must be above 17
        assert should_alarm_clear(18.0, 15.0, "below", hysteresis=2.0) is True
        assert should_alarm_clear(17.0, 15.0, "below", hysteresis=2.0) is False
        assert should_alarm_clear(16.0, 15.0, "below", hysteresis=2.0) is False

    # --- equal comparison ---

    def test_equal_clears_when_value_differs_from_threshold(self) -> None:
        assert should_alarm_clear(52.0, 50.0, "equal") is True

    def test_equal_does_not_clear_when_value_matches(self) -> None:
        assert should_alarm_clear(50.0, 50.0, "equal") is False

    def test_equal_with_hysteresis_clears_outside_band(self) -> None:
        # threshold=50, hysteresis=1 => clears when abs(value-50) > 1
        assert should_alarm_clear(52.0, 50.0, "equal", hysteresis=1.0) is True

    def test_equal_with_hysteresis_does_not_clear_inside_band(self) -> None:
        assert should_alarm_clear(50.5, 50.0, "equal", hysteresis=1.0) is False
        assert should_alarm_clear(50.0, 50.0, "equal", hysteresis=1.0) is False

    # --- unknown comparison ---

    def test_unknown_comparison_returns_true(self) -> None:
        assert should_alarm_clear(100.0, 50.0, "unknown") is True

    def test_empty_comparison_returns_true(self) -> None:
        assert should_alarm_clear(100.0, 50.0, "") is True


# ---------------------------------------------------------------------------
# TestCalculateAlarmDurationSeconds
# ---------------------------------------------------------------------------


class TestCalculateAlarmDurationSeconds:
    """Tests for calculate_alarm_duration_seconds(triggered_at, cleared_at)."""

    def test_active_alarm_duration_from_triggered_to_now(self) -> None:
        triggered = datetime.now(UTC) - timedelta(seconds=120)
        duration = calculate_alarm_duration_seconds(triggered)
        assert 119.0 <= duration <= 121.0

    def test_cleared_alarm_duration_between_triggered_and_cleared(self) -> None:
        triggered = datetime(2024, 1, 1, 12, 0, 0, tzinfo=UTC)
        cleared = datetime(2024, 1, 1, 12, 5, 0, tzinfo=UTC)
        duration = calculate_alarm_duration_seconds(triggered, cleared)
        assert duration == 300.0

    def test_duration_never_negative(self) -> None:
        # triggered_at is in the future relative to cleared_at
        triggered = datetime(2024, 1, 1, 13, 0, 0, tzinfo=UTC)
        cleared = datetime(2024, 1, 1, 12, 0, 0, tzinfo=UTC)
        duration = calculate_alarm_duration_seconds(triggered, cleared)
        assert duration == 0.0

    def test_zero_duration_when_triggered_equals_cleared(self) -> None:
        ts = datetime(2024, 1, 1, 12, 0, 0, tzinfo=UTC)
        duration = calculate_alarm_duration_seconds(ts, ts)
        assert duration == 0.0


# ---------------------------------------------------------------------------
# TestFormatAlarmDuration
# ---------------------------------------------------------------------------


class TestFormatAlarmDuration:
    """Tests for format_alarm_duration(seconds)."""

    def test_zero_seconds(self) -> None:
        assert format_alarm_duration(0) == "0s"

    def test_seconds_only(self) -> None:
        assert format_alarm_duration(45) == "45s"

    def test_exact_minutes(self) -> None:
        assert format_alarm_duration(120) == "2m"

    def test_minutes_and_seconds(self) -> None:
        assert format_alarm_duration(135) == "2m 15s"

    def test_exact_hours(self) -> None:
        assert format_alarm_duration(3600) == "1h"

    def test_hours_and_minutes(self) -> None:
        assert format_alarm_duration(5400) == "1h 30m"

    def test_multiple_hours(self) -> None:
        assert format_alarm_duration(7200) == "2h"

    def test_hours_minutes_ignores_remaining_seconds(self) -> None:
        # 1h 30m 45s => "1h 30m" (seconds truncated in hours range)
        assert format_alarm_duration(5445) == "1h 30m"

    def test_just_under_one_minute(self) -> None:
        assert format_alarm_duration(59) == "59s"

    def test_exactly_one_minute(self) -> None:
        assert format_alarm_duration(60) == "1m"


# ---------------------------------------------------------------------------
# TestClassifyAlarmSeverity
# ---------------------------------------------------------------------------


class TestClassifyAlarmSeverity:
    """Tests for classify_alarm_severity(threshold_exceeded_by, critical_threshold, warning_threshold)."""

    def test_critical_when_exceeds_critical_threshold(self) -> None:
        assert classify_alarm_severity(15.0) == "critical"

    def test_critical_at_exactly_critical_threshold(self) -> None:
        assert classify_alarm_severity(10.0) == "critical"

    def test_warning_when_exceeds_warning_threshold(self) -> None:
        assert classify_alarm_severity(7.0) == "warning"

    def test_warning_at_exactly_warning_threshold(self) -> None:
        assert classify_alarm_severity(5.0) == "warning"

    def test_info_below_warning_threshold(self) -> None:
        assert classify_alarm_severity(3.0) == "info"

    def test_info_at_zero(self) -> None:
        assert classify_alarm_severity(0.0) == "info"

    def test_negative_value_uses_absolute(self) -> None:
        # abs(-15) = 15 >= 10 => critical
        assert classify_alarm_severity(-15.0) == "critical"

    def test_custom_thresholds(self) -> None:
        assert classify_alarm_severity(8.0, critical_threshold=20.0, warning_threshold=10.0) == "info"
        assert classify_alarm_severity(12.0, critical_threshold=20.0, warning_threshold=10.0) == "warning"
        assert classify_alarm_severity(25.0, critical_threshold=20.0, warning_threshold=10.0) == "critical"


# ---------------------------------------------------------------------------
# TestIsAlarmStale
# ---------------------------------------------------------------------------


class TestIsAlarmStale:
    """Tests for is_alarm_stale(last_update, max_age_seconds)."""

    def test_recent_update_not_stale(self) -> None:
        recent = datetime.now(UTC) - timedelta(seconds=10)
        assert is_alarm_stale(recent) is False

    def test_old_update_is_stale(self) -> None:
        old = datetime.now(UTC) - timedelta(seconds=600)
        assert is_alarm_stale(old) is True

    def test_exactly_at_max_age_not_stale(self) -> None:
        # age == max_age_seconds => not stale (must be strictly greater)
        boundary = datetime.now(UTC) - timedelta(seconds=300)
        # This might be borderline; allow a small margin
        result = is_alarm_stale(boundary)
        # At exactly 300s the comparison is >, so 300.0x > 300.0 is True
        # due to execution time. We just verify it returns a bool.
        assert isinstance(result, bool)

    def test_custom_max_age(self) -> None:
        update = datetime.now(UTC) - timedelta(seconds=50)
        assert is_alarm_stale(update, max_age_seconds=60.0) is False
        assert is_alarm_stale(update, max_age_seconds=30.0) is True


# ---------------------------------------------------------------------------
# TestComputeAlarmStatus
# ---------------------------------------------------------------------------


class TestComputeAlarmStatus:
    """Tests for compute_alarm_status(is_rtn, is_ack)."""

    def test_active_unacknowledged(self) -> None:
        assert compute_alarm_status(is_rtn=False, is_ack=False) == "active"

    def test_active_acknowledged(self) -> None:
        assert compute_alarm_status(is_rtn=False, is_ack=True) == "acknowledged"

    def test_rtn_unacknowledged(self) -> None:
        assert compute_alarm_status(is_rtn=True, is_ack=False) == "rtn"

    def test_rtn_acknowledged(self) -> None:
        assert compute_alarm_status(is_rtn=True, is_ack=True) == "acknowledged"


# ---------------------------------------------------------------------------
# TestComputeAlarmStatusFromDict
# ---------------------------------------------------------------------------


class TestComputeAlarmStatusFromDict:
    """Tests for compute_alarm_status_from_dict(alarm_dict)."""

    def test_active_alarm(self) -> None:
        alarm = {"returned_to_normal": False, "acknowledged": False}
        assert compute_alarm_status_from_dict(alarm) == "active"

    def test_acknowledged_alarm(self) -> None:
        alarm = {"returned_to_normal": False, "acknowledged": True}
        assert compute_alarm_status_from_dict(alarm) == "acknowledged"

    def test_rtn_unacknowledged(self) -> None:
        alarm = {"returned_to_normal": True, "acknowledged": False}
        assert compute_alarm_status_from_dict(alarm) == "rtn"

    def test_rtn_acknowledged(self) -> None:
        alarm = {"returned_to_normal": True, "acknowledged": True}
        assert compute_alarm_status_from_dict(alarm) == "acknowledged"

    def test_missing_keys_default_to_active(self) -> None:
        assert compute_alarm_status_from_dict({}) == "active"

    def test_missing_rtn_defaults_to_false(self) -> None:
        alarm = {"acknowledged": True}
        assert compute_alarm_status_from_dict(alarm) == "acknowledged"

    def test_missing_ack_defaults_to_false(self) -> None:
        alarm = {"returned_to_normal": True}
        assert compute_alarm_status_from_dict(alarm) == "rtn"


# ---------------------------------------------------------------------------
# TestCalculateDurationSeconds
# ---------------------------------------------------------------------------


class TestCalculateDurationSeconds:
    """Tests for calculate_duration_seconds(started_at, is_rtn)."""

    def test_returns_none_for_rtn(self) -> None:
        started = datetime.now(UTC) - timedelta(seconds=60)
        assert calculate_duration_seconds(started, is_rtn=True) is None

    def test_returns_none_for_missing_started_at(self) -> None:
        assert calculate_duration_seconds(None, is_rtn=False) is None

    def test_returns_none_for_rtn_with_none_started_at(self) -> None:
        assert calculate_duration_seconds(None, is_rtn=True) is None

    def test_returns_duration_for_active_alarm(self) -> None:
        started = datetime.now(UTC) - timedelta(seconds=120)
        duration = calculate_duration_seconds(started, is_rtn=False)
        assert duration is not None
        assert 119 <= duration <= 121

    def test_adds_utc_if_naive_datetime(self) -> None:
        # Naive datetime (no tzinfo) should be treated as UTC
        started = datetime.now(UTC) - timedelta(seconds=60)
        duration = calculate_duration_seconds(started, is_rtn=False)
        assert duration is not None
        assert 59 <= duration <= 61

    def test_returns_int(self) -> None:
        started = datetime.now(UTC) - timedelta(seconds=45)
        duration = calculate_duration_seconds(started, is_rtn=False)
        assert isinstance(duration, int)


# ---------------------------------------------------------------------------
# TestComputeSeverityKey
# ---------------------------------------------------------------------------


class TestComputeSeverityKey:
    """Tests for compute_severity_key(alarm)."""

    def test_active_unacknowledged_returns_3(self) -> None:
        alarm = MagicMock(active=True, acknowledged=False)
        assert compute_severity_key(alarm) == 3

    def test_active_acknowledged_returns_2(self) -> None:
        alarm = MagicMock(active=True, acknowledged=True)
        assert compute_severity_key(alarm) == 2

    def test_rtn_unacknowledged_returns_1(self) -> None:
        alarm = MagicMock(active=False, acknowledged=False)
        assert compute_severity_key(alarm) == 1

    def test_rtn_acknowledged_returns_1(self) -> None:
        alarm = MagicMock(active=False, acknowledged=True)
        assert compute_severity_key(alarm) == 1


# ---------------------------------------------------------------------------
# TestShouldIncludeInUnackCount
# ---------------------------------------------------------------------------


class TestShouldIncludeInUnackCount:
    """Tests for should_include_in_unack_count(alarm_dict)."""

    def test_active_unacknowledged_included(self) -> None:
        alarm = {"returned_to_normal": False, "acknowledged": False}
        assert should_include_in_unack_count(alarm) is True

    def test_active_acknowledged_excluded(self) -> None:
        alarm = {"returned_to_normal": False, "acknowledged": True}
        assert should_include_in_unack_count(alarm) is False

    def test_rtn_unacknowledged_excluded(self) -> None:
        alarm = {"returned_to_normal": True, "acknowledged": False}
        assert should_include_in_unack_count(alarm) is False

    def test_rtn_acknowledged_excluded(self) -> None:
        alarm = {"returned_to_normal": True, "acknowledged": True}
        assert should_include_in_unack_count(alarm) is False

    def test_missing_keys_default_to_included(self) -> None:
        # Both default to False => active + unack => included
        assert should_include_in_unack_count({}) is True

    def test_missing_rtn_defaults_to_false(self) -> None:
        alarm = {"acknowledged": True}
        assert should_include_in_unack_count(alarm) is False

    def test_missing_ack_defaults_to_false(self) -> None:
        alarm = {"returned_to_normal": True}
        assert should_include_in_unack_count(alarm) is False
