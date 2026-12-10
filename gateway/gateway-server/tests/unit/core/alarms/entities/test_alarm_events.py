# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for AlarmEvent."""

from datetime import UTC, datetime

import pytest

from src.core.alarms.entities import AlarmEvent

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# TestAlarmEvent
# ---------------------------------------------------------------------------


class TestAlarmEventInit:
    """Tests for AlarmEvent dataclass initialization."""

    def test_auto_populates_timestamp(self) -> None:
        before = datetime.now(UTC)
        event = AlarmEvent(node_id="node-1", alarm_id=0, is_active=True, feature_set="envsns")
        after = datetime.now(UTC)
        assert event.timestamp is not None
        assert before <= event.timestamp <= after

    def test_preserves_provided_timestamp(self) -> None:
        ts = datetime(2024, 7, 1, 12, 0, 0, tzinfo=UTC)
        event = AlarmEvent(node_id="node-1", alarm_id=0, is_active=True, timestamp=ts, feature_set="envsns")
        assert event.timestamp == ts

    def test_default_causality(self) -> None:
        event = AlarmEvent(node_id="node-1", alarm_id=0, is_active=True, feature_set="envsns")
        assert event.causality == "unknown"

    def test_feature_set_is_required(self) -> None:
        """No alarm names a feature set by default: the framework knows no pack's sets."""
        with pytest.raises(TypeError, match="feature_set"):
            AlarmEvent(node_id="node-1", alarm_id=0, is_active=True)  # type: ignore[call-arg]

    def test_default_event_type(self) -> None:
        event = AlarmEvent(node_id="node-1", alarm_id=0, is_active=True, feature_set="envsns")
        assert event.event_type == "alarm_active"

    def test_default_temperatures_is_none(self) -> None:
        event = AlarmEvent(node_id="node-1", alarm_id=0, is_active=True, feature_set="envsns")
        assert event.temperatures is None

    def test_default_message_is_none(self) -> None:
        event = AlarmEvent(node_id="node-1", alarm_id=0, is_active=True, feature_set="envsns")
        assert event.message is None

    def test_stores_all_fields(self) -> None:
        ts = datetime(2024, 7, 1, 12, 0, 0, tzinfo=UTC)
        event = AlarmEvent(
            node_id="node-42",
            alarm_id=5,
            is_active=False,
            causality="threshold",
            event_type="alarm_rtn",
            timestamp=ts,
            temperatures=[20.0, 25.0, None],
            feature_set="envsns",
            message="Pump fault alarm",
        )
        assert event.node_id == "node-42"
        assert event.alarm_id == 5
        assert event.is_active is False
        assert event.causality == "threshold"
        assert event.event_type == "alarm_rtn"
        assert event.timestamp == ts
        assert event.temperatures == [20.0, 25.0, None]
        assert event.feature_set == "envsns"
        assert event.message == "Pump fault alarm"

    def test_is_active_true(self) -> None:
        event = AlarmEvent(node_id="node-1", alarm_id=0, is_active=True, feature_set="envsns")
        assert event.is_active is True

    def test_is_active_false(self) -> None:
        event = AlarmEvent(node_id="node-1", alarm_id=0, is_active=False, feature_set="envsns")
        assert event.is_active is False
