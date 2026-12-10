# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for AlarmState dataclass."""

from datetime import UTC, datetime

import pytest

from src.core.alarms.use_cases.alarm_manager import AlarmState

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# TestAlarmStateInit
# ---------------------------------------------------------------------------


class TestAlarmStateInit:
    """Tests for AlarmState.__init__."""

    def test_creates_with_required_fields(self) -> None:
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        assert alarm.node_id == "node-1"
        assert alarm.alarm_id == 0
        assert alarm.causality == "threshold"

    def test_generates_unique_uuid(self) -> None:
        a = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        b = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        assert a.id != b.id
        # UUID4 format: 8-4-4-4-12 hex digits
        assert len(a.id) == 36

    def test_auto_populates_started_at(self) -> None:
        before = datetime.now(UTC)
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        after = datetime.now(UTC)
        assert before <= alarm.started_at <= after

    def test_uses_provided_started_at(self) -> None:
        ts = datetime(2024, 6, 15, 12, 0, 0, tzinfo=UTC)
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", started_at=ts, feature_set="envsns")
        assert alarm.started_at == ts

    def test_trip_value_matches_current_value(self) -> None:
        alarm = AlarmState(
            node_id="node-1",
            alarm_id=0,
            causality="threshold",
            current_value=87.5,
            feature_set="envsns",
        )
        assert alarm.trip_value == 87.5
        assert alarm.trip_value == alarm.current_value

    def test_sensor_errors_defaults_to_empty_list(self) -> None:
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        assert alarm.sensor_errors == []

    def test_all_optional_fields(self) -> None:
        ts = datetime(2024, 6, 15, 12, 0, 0, tzinfo=UTC)
        alarm = AlarmState(
            node_id="node-1",
            alarm_id=5,
            causality="both",
            message="High temp on Sensor A",
            started_at=ts,
            sensor_channel=3,
            sensor_name="Sensor A",
            threshold_trip=85.0,
            threshold_rtn=80.0,
            detail={"sample_window_s": 30},
            current_value=90.0,
            has_sensor_error=True,
            sensor_errors=[3, 4],
            feature_set="envsns",
        )
        assert alarm.message == "High temp on Sensor A"
        assert alarm.sensor_channel == 3
        assert alarm.sensor_name == "Sensor A"
        assert alarm.threshold_trip == 85.0
        assert alarm.threshold_rtn == 80.0
        assert alarm.current_value == 90.0
        assert alarm.detail == {"sample_window_s": 30}
        assert alarm.has_sensor_error is True
        assert alarm.sensor_errors == [3, 4]
        # Defaults for ack/rtn lifecycle fields
        assert alarm.acknowledged is False
        assert alarm.acknowledged_at is None
        assert alarm.acknowledged_by is None
        assert alarm.returned_to_normal is False
        assert alarm.rtn_at is None
        assert alarm.occurrence_count == 1
        assert alarm.previous_rtn_at is None


# ---------------------------------------------------------------------------
# TestAlarmStateAcknowledge
# ---------------------------------------------------------------------------


class TestAlarmStateAcknowledge:
    """Tests for AlarmState.acknowledge()."""

    def test_sets_flags_with_user_id(self) -> None:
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
# TestAlarmStateToDict
# ---------------------------------------------------------------------------


class TestAlarmStateToDict:
    """Tests for AlarmState.to_dict()."""

    def test_includes_all_fields(self) -> None:
        ts = datetime(2024, 6, 15, 12, 0, 0, tzinfo=UTC)
        alarm = AlarmState(
            node_id="node-1",
            alarm_id=5,
            causality="both",
            message="High temp on Sensor A",
            started_at=ts,
            sensor_channel=3,
            sensor_name="Sensor A",
            threshold_trip=85.0,
            threshold_rtn=80.0,
            detail={"sample_window_s": 30},
            current_value=90.0,
            has_sensor_error=False,
            sensor_errors=[],
            feature_set="envsns",
        )

        d = alarm.to_dict()

        # Verify every expected key is present
        expected_keys = {
            "id",
            "node_id",
            "alarm_id",
            "causality",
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
            "sample_window_s",
            "trip_value",
            "trip_at",
            "has_sensor_error",
            "sensor_errors",
            "feature_set",
            "alarm_type",
        }
        assert set(d.keys()) == expected_keys

        # Verify values map correctly
        assert d["id"] == alarm.id
        assert d["node_id"] == "node-1"
        assert d["alarm_id"] == 5
        assert d["causality"] == "both"
        assert d["message"] == "High temp on Sensor A"
        assert d["started_at"] == ts
        assert d["acknowledged"] is False
        assert d["acknowledged_at"] is None
        assert d["acknowledged_by"] is None
        assert d["returned_to_normal"] is False
        assert d["rtn_at"] is None
        assert d["occurrence_count"] == 1
        assert d["previous_rtn_at"] is None
        assert d["sensor_channel"] == 3
        assert d["sensor_name"] == "Sensor A"
        assert d["threshold_trip"] == 85.0
        assert d["threshold_rtn"] == 80.0
        assert d["current_value"] == 90.0
        assert d["sample_window_s"] == 30
        assert d["trip_value"] == 90.0
        assert d["trip_at"] == ts
        assert d["has_sensor_error"] is False
        assert d["sensor_errors"] == []

    def test_a_recorded_field_never_replaces_a_core_field(self) -> None:
        alarm = AlarmState(
            node_id="node-1",
            alarm_id=0,
            causality="threshold",
            feature_set="envsns",
            threshold_trip=85.0,
            detail={"threshold_trip": 1.0, "sample_window_s": 30},
        )

        d = alarm.to_dict()

        assert d["threshold_trip"] == 85.0
        assert d["sample_window_s"] == 30

    def test_includes_ack_fields_when_acknowledged(self) -> None:
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        alarm.acknowledge(user_id="admin")

        d = alarm.to_dict()

        assert d["acknowledged"] is True
        assert d["acknowledged_by"] == "admin"
        assert isinstance(d["acknowledged_at"], datetime)

    def test_includes_rtn_fields_when_rtn(self) -> None:
        rtn_time = datetime(2024, 6, 15, 13, 0, 0, tzinfo=UTC)
        alarm = AlarmState(node_id="node-1", alarm_id=0, causality="threshold", feature_set="envsns")
        alarm.returned_to_normal = True
        alarm.rtn_at = rtn_time

        d = alarm.to_dict()

        assert d["returned_to_normal"] is True
        assert d["rtn_at"] == rtn_time
