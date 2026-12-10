# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for AlarmState domain entity."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import ClassVar

import pytest

from src.core.alarms.entities.alarm_state import AlarmState

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------


class TestAlarmStateConstruction:
    """Tests for AlarmState.__init__ defaults and field assignment."""

    def test_required_fields_only(self) -> None:
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        assert alarm.node_id == "node-1"
        assert alarm.alarm_id == 0
        assert alarm.causality == "threshold"

    def test_feature_set_is_required(self) -> None:
        """No alarm names a feature set by default: the framework knows no pack's sets."""
        with pytest.raises(TypeError, match="feature_set"):
            AlarmState(node_id="node-1", alarm_id=0, causality="threshold")  # type: ignore[call-arg]

    def test_defaults_alarm_type(self) -> None:
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        assert alarm.feature_set == "envsns"
        assert alarm.alarm_type == "high_temperature"

    def test_generates_unique_uuid(self) -> None:
        a = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        b = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        assert a.id != b.id
        assert len(a.id) == 36  # UUID4 format

    def test_occurrence_count_starts_at_one(self) -> None:
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        assert alarm.occurrence_count == 1

    def test_trip_value_equals_initial_current_value(self) -> None:
        alarm = AlarmState(
            node_id="node-1",
            alarm_id=0,
            causality="threshold",
            current_value=87.5,
            feature_set="envsns",
        )
        assert alarm.trip_value == 87.5
        assert alarm.trip_value == alarm.current_value

    def test_trip_value_none_when_no_current_value(self) -> None:
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        assert alarm.trip_value is None

    def test_sensor_errors_defaults_to_empty_list(self) -> None:
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        assert alarm.sensor_errors == []

    def test_lifecycle_fields_default_to_unacknowledged(self) -> None:
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        assert alarm.acknowledged is False
        assert alarm.acknowledged_at is None
        assert alarm.acknowledged_by is None
        assert alarm.returned_to_normal is False
        assert alarm.rtn_at is None
        assert alarm.previous_rtn_at is None

    def test_auto_populates_started_at(self) -> None:
        before = datetime.now(UTC)
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        after = datetime.now(UTC)
        assert before <= alarm.started_at <= after

    def test_uses_provided_started_at(self) -> None:
        ts = datetime(2024, 6, 15, 12, 0, 0, tzinfo=UTC)
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", started_at=ts, feature_set="envsns")
        assert alarm.started_at == ts


# ---------------------------------------------------------------------------
# Acknowledge
# ---------------------------------------------------------------------------


class TestAlarmStateAcknowledge:
    """Tests for AlarmState.acknowledge()."""

    def test_sets_acknowledged_fields(self) -> None:
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        before = datetime.now(UTC)
        alarm.acknowledge(user_id="admin")
        after = datetime.now(UTC)

        assert alarm.acknowledged is True
        assert alarm.acknowledged_by == "admin"
        assert alarm.acknowledged_at is not None
        assert before <= alarm.acknowledged_at <= after

    def test_works_without_user_id(self) -> None:
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        alarm.acknowledge()

        assert alarm.acknowledged is True
        assert alarm.acknowledged_by is None
        assert alarm.acknowledged_at is not None


# ---------------------------------------------------------------------------
# Serialization via to_dict
# ---------------------------------------------------------------------------


class TestAlarmStateToDict:
    """Tests for AlarmState.to_dict()."""

    EXPECTED_KEYS: ClassVar[set[str]] = {
        "id",
        "node_id",
        "alarm_id",
        "causality",
        "feature_set",
        "alarm_type",
        "message",
        "started_at",
        "acknowledged",
        "acknowledged_at",
        "acknowledged_by",
        "returned_to_normal",
        "rtn_at",
        "occurrence_count",
        "previous_rtn_at",
        "sensor_channel",
        "sensor_name",
        "threshold_trip",
        "threshold_rtn",
        "threshold_unit",
        "current_value",
        "trip_value",
        "trip_at",
        "has_sensor_error",
        "sensor_errors",
    }

    def test_returns_all_keys(self) -> None:
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        d = alarm.to_dict()
        assert set(d.keys()) == self.EXPECTED_KEYS

    def test_values_map_correctly(self) -> None:
        ts = datetime(2024, 6, 15, 12, 0, 0, tzinfo=UTC)
        alarm = AlarmState(
            node_id="node-1",
            alarm_id=5,
            causality="both",
            feature_set="envsns",
            alarm_type="sensor_failure",
            message="Humidity sensor failed",
            started_at=ts,
            sensor_channel=3,
            current_value=90.0,
        )
        d = alarm.to_dict()
        assert d["node_id"] == "node-1"
        assert d["alarm_id"] == 5
        assert d["causality"] == "both"
        assert d["feature_set"] == "envsns"
        assert d["alarm_type"] == "sensor_failure"
        assert d["message"] == "Humidity sensor failed"
        assert d["started_at"] == ts
        assert d["current_value"] == 90.0
        assert d["trip_value"] == 90.0
        assert d["trip_at"] == ts
