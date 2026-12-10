# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for alarm_detail_builder — pure transformation from alarm dicts to AlarmDetail."""

from datetime import UTC, datetime
from typing import Any

import pytest

from src.core.alarms.use_cases.queries.build_alarm_detail import build_alarm_detail

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_alarm_dict(**overrides: Any) -> Any:
    """Create a minimal alarm dict with sensible defaults."""
    base = {
        "id": "uuid-001",
        "alarm_id": 0,
        "started_at": datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC),
        "returned_to_normal": False,
        "acknowledged": False,
        "message": "Test alarm",
        "alarm_type": "high_temperature",
        "feature_set": "envsns",
        "sensor_channel": 0,
        "current_value": 90.0,
        "threshold_trip": 85.0,
        "threshold_rtn": 75.0,
        "causality": "threshold",
        "sensor_name": "Probe 1",
        "has_sensor_error": False,
        "sensor_errors": [],
        "trip_value": 90.0,
        "trip_at": datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC),
        "occurrence_count": 1,
        "previous_rtn_at": None,
        "acknowledged_at": None,
        "acknowledged_by": None,
        "rtn_at": None,
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# build_alarm_detail — minimal / default fields
# ---------------------------------------------------------------------------


class TestBuildAlarmDetailMinimal:
    """Test with minimal alarm dict and default parameters."""

    def test_minimal_alarm_dict_produces_valid_detail(self) -> None:
        alarm = _make_alarm_dict()

        result = build_alarm_detail(
            node_id="node-001",
            node_name="Test WP",
            alarm_dict=alarm,
        )

        assert result.id == "uuid-001"
        assert result.alarm_id == 0
        assert result.node_id == "node-001"
        assert result.node_name == "Test WP"
        assert result.active is True
        assert result.acknowledged is False
        assert result.message == "Test alarm"
        assert result.sensor_id == 0
        assert result.sensor_value == 90.0
        assert result.threshold == 85.0
        assert result.threshold_rtn == 75.0
        assert result.sensor_name == "Probe 1"
        assert result.description is None  # No threshold_cache

    def test_none_node_name_falls_back_to_node_id(self) -> None:
        alarm = _make_alarm_dict()

        result = build_alarm_detail(
            node_id="node-099",
            node_name=None,
            alarm_dict=alarm,
        )

        assert result.node_name == "node-099"

    def test_empty_alarm_dict_uses_defaults(self) -> None:
        """Bare minimum dict — only 'id' and 'started_at' present."""
        alarm = {
            "id": "bare-uuid",
            "started_at": datetime(2025, 1, 1, tzinfo=UTC),
        }

        result = build_alarm_detail(
            node_id="node-001",
            node_name="Bare",
            alarm_dict=alarm,
        )

        assert result.id == "bare-uuid"
        assert result.active is True  # returned_to_normal defaults False
        assert result.message == "Alarm 0"  # fallback message
        assert result.occurrence_count == 1


# ---------------------------------------------------------------------------
# build_alarm_detail — non-temperature alarms
# ---------------------------------------------------------------------------


class TestBuildAlarmDetailNonTemperature:
    """An alarm whose device reports no temperatures.

    The builder infers this from the alarm and its readings, not from the
    device's role: `bus_fault` carries no channel, so there is no live
    temperature to attach regardless of what else the device is.
    """

    def test_non_temperature_alarm_builds_successfully(self) -> None:
        alarm = _make_alarm_dict(alarm_type="bus_fault", alarm_id=3)

        result = build_alarm_detail(
            node_id="node-001",
            node_name="Unit Row 1",
            alarm_dict=alarm,
        )

        assert result.type.value == "bus_fault"
        assert result.node_name == "Unit Row 1"
        assert result.sensor_value == 90.0


# ---------------------------------------------------------------------------
# build_alarm_detail — duration calculation
# ---------------------------------------------------------------------------


class TestBuildAlarmDetailDuration:
    """Test duration calculation."""

    def test_active_alarm_has_positive_duration(self) -> None:
        # started_at in the past
        alarm = _make_alarm_dict(
            started_at=datetime(2020, 1, 1, 0, 0, 0, tzinfo=UTC),
        )

        result = build_alarm_detail(
            node_id="node-001",
            node_name="Test WP",
            alarm_dict=alarm,
        )

        assert result.duration is not None
        assert result.duration > 0

    def test_rtn_alarm_has_no_duration(self) -> None:
        alarm = _make_alarm_dict(returned_to_normal=True)

        result = build_alarm_detail(
            node_id="node-001",
            node_name="Test WP",
            alarm_dict=alarm,
        )

        assert result.duration is None
