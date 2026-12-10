# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for alarm enrichment pipeline.

Tests the pure function enrich_alarm_event() which consolidates
alarm data enrichment logic from AlarmManager.process_alarm_events().
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest

from src.core.alarms.use_cases.alarm_manager import (
    AlarmEvent,
    EnrichedAlarmData,
    enrich_alarm_event,
)

pytestmark = pytest.mark.unit

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _make_event(**overrides: Any) -> AlarmEvent:
    """Create an AlarmEvent with sensible defaults."""
    defaults = {
        "node_id": "node-001",
        "alarm_id": 3,
        "is_active": True,
        "causality": "threshold",
        "event_type": "alarm_active",
        "feature_set": "probe",
        "timestamp": datetime(2025, 1, 15, 12, 0, 0, tzinfo=UTC),
    }
    defaults.update(overrides)
    return AlarmEvent(**defaults)


def _make_threshold_config(**overrides: Any) -> dict[str, Any]:
    """Create a threshold config dict with sensible defaults."""
    defaults = {
        "alarm_id": 3,
        "channel": 5,
        "threshold_trip": 40.0,
        "threshold_rtn": 38.0,
    }
    defaults.update(overrides)
    return defaults


def _channel_names(channels: dict[str, str] | None = None) -> Callable[[int], str | None]:
    """How a device names its channels, as a threshold source answers: *channels* by number."""
    if channels is None:
        channels = {
            "5": "Inlet",
            "6": "Outlet",
            "7": "Ambient",
        }
    return lambda channel: channels.get(str(channel))


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestEnrichAlarmEventNoConfig:
    """No threshold config — returns defaults."""

    def test_no_config_returns_alarm_type_from_classifier(self) -> None:
        event = _make_event(feature_set="probe", causality="threshold", alarm_id=3)
        result = enrich_alarm_event(event, threshold_config=None, channel_names=None)

        # classify_alarm_type("probe", "threshold", 3) -> "high_temperature": no
        # catalog maps the id, so the terminal default applies
        assert result.alarm_type == "high_temperature"

    def test_no_config_returns_fallback_message(self) -> None:
        event = _make_event()
        result = enrich_alarm_event(event, threshold_config=None, channel_names=None)
        assert result.message == "Sensor 3 alarm"

    def test_no_config_returns_no_sensor_info(self) -> None:
        event = _make_event()
        result = enrich_alarm_event(event, threshold_config=None, channel_names=None)
        assert result.sensor_channel is None
        assert result.sensor_name is None
        assert result.threshold_trip is None
        assert result.threshold_rtn is None

    def test_no_config_records_nothing_of_a_pack(self) -> None:
        event = _make_event()
        result = enrich_alarm_event(event, threshold_config=None, channel_names=None)
        assert result.detail == {}

    def test_no_config_returns_no_sensor_error(self) -> None:
        event = _make_event(causality="threshold")
        result = enrich_alarm_event(event, threshold_config=None, channel_names=None)
        assert result.has_sensor_error is False


class TestEnrichAlarmEventWithThresholdConfig:
    """With threshold config — extracts the channel and the trip and return levels."""

    def test_extracts_sensor_channel(self) -> None:
        event = _make_event()
        config = _make_threshold_config(channel=5)
        result = enrich_alarm_event(event, threshold_config=config, channel_names=None)
        assert result.sensor_channel == 5

    def test_extracts_threshold_trip(self) -> None:
        event = _make_event()
        config = _make_threshold_config(threshold_trip=40.0)
        result = enrich_alarm_event(event, threshold_config=config, channel_names=None)
        assert result.threshold_trip == 40.0

    def test_extracts_threshold_rtn(self) -> None:
        event = _make_event()
        config = _make_threshold_config(threshold_rtn=38.0)
        result = enrich_alarm_event(event, threshold_config=config, channel_names=None)
        assert result.threshold_rtn == 38.0

    def test_fallback_sensor_name_without_names(self) -> None:
        event = _make_event()
        config = _make_threshold_config(channel=5)
        result = enrich_alarm_event(event, threshold_config=config, channel_names=None)
        assert result.sensor_name == "Sensor 5"

    def test_message_from_formatter(self) -> None:
        """Without pre-formatted message, uses AlarmMessageFormatter."""
        event = _make_event(causality="threshold", message=None)
        config = _make_threshold_config(channel=5)
        result = enrich_alarm_event(event, threshold_config=config, channel_names=None)
        assert result.message == "Sensor 5 threshold alarm"

    def test_a_pack_s_formatter_words_the_alarm(self) -> None:
        event = _make_event(causality="rate", message=None)
        config = _make_threshold_config(channel=5)

        def pack_wording(causality: str, threshold: Any, _names: Any) -> str:
            return f"{causality} on {threshold['channel']}"

        result = enrich_alarm_event(event, config, None, format_message=pack_wording)
        assert result.message == "rate on 5"

    def test_a_formatter_that_cannot_read_the_threshold_words_the_alarm_by_its_id(self) -> None:
        event = _make_event(causality="threshold", message=None, alarm_id=3)

        def unreadable(_causality: str, threshold: Any, _names: Any) -> str:
            return str(threshold["missing"])

        result = enrich_alarm_event(event, _make_threshold_config(), None, format_message=unreadable)
        assert result.message == "Sensor 3 alarm"

    def test_the_pack_s_record_is_carried(self) -> None:
        event = _make_event()
        result = enrich_alarm_event(event, _make_threshold_config(), None, record={"sample_window_s": 30})
        assert result.detail == {"sample_window_s": 30}


class TestEnrichAlarmEventWithChannelNames:
    """With the device's channel names, sensor names come from them."""

    def test_sensor_name_from_the_device(self) -> None:
        event = _make_event()
        config = _make_threshold_config(channel=5)
        names = _channel_names({"5": "Inlet", "6": "Outlet"})
        result = enrich_alarm_event(event, threshold_config=config, channel_names=names)
        assert result.sensor_name == "Inlet"

    def test_sensor_name_fallback_when_the_device_names_no_such_channel(self) -> None:
        event = _make_event()
        config = _make_threshold_config(channel=99)
        names = _channel_names({"5": "Inlet"})
        result = enrich_alarm_event(event, threshold_config=config, channel_names=names)
        assert result.sensor_name == "Sensor 99"

    def test_message_uses_the_device_s_sensor_names(self) -> None:
        """AlarmMessageFormatter builds messages with the device's sensor names."""
        event = _make_event(causality="threshold", message=None)
        config = _make_threshold_config(channel=5)
        names = _channel_names({"5": "Inlet"})
        result = enrich_alarm_event(event, threshold_config=config, channel_names=names)
        assert "Inlet" in result.message


class TestEnrichAlarmEventSensorError:
    """Sensor error causality: has_sensor_error=True."""

    def test_sensor_error_detected(self) -> None:
        event = _make_event(causality="sensor_error")
        result = enrich_alarm_event(event, threshold_config=None, channel_names=None)
        assert result.has_sensor_error is True

    def test_sensor_error_alarm_type(self) -> None:
        event = _make_event(causality="sensor_error", feature_set="probe")
        result = enrich_alarm_event(event, threshold_config=None, channel_names=None)
        # classify_alarm_type("probe", "sensor_error", ...) -> "sensor_failure"
        assert result.alarm_type == "sensor_failure"

    def test_non_sensor_error_has_no_error(self) -> None:
        event = _make_event(causality="threshold")
        result = enrich_alarm_event(event, threshold_config=None, channel_names=None)
        assert result.has_sensor_error is False


class TestEnrichAlarmEventPreFormattedMessage:
    """Pre-formatted message (event.message set): uses event.message instead of formatter."""

    def test_uses_event_message(self) -> None:
        event = _make_event(
            feature_set="envsns",
            causality="binary",
            alarm_id=4,
            message="Sensor board not responding",
        )
        result = enrich_alarm_event(event, threshold_config=None, channel_names=None)
        assert result.message == "Sensor board not responding"

    def test_preformatted_message_skips_formatter(self) -> None:
        """Even with threshold config, pre-formatted message takes precedence."""
        event = _make_event(
            message="Custom alarm message",
            causality="threshold",
        )
        config = _make_threshold_config(channel=5)
        names = _channel_names({"5": "Inlet"})
        result = enrich_alarm_event(event, threshold_config=config, channel_names=names)
        assert result.message == "Custom alarm message"

    def test_preformatted_message_still_extracts_config(self) -> None:
        """Pre-formatted message doesn't prevent threshold/sensor extraction."""
        event = _make_event(
            message="Custom message",
            causality="threshold",
        )
        config = _make_threshold_config(channel=5, threshold_trip=40.0)
        names = _channel_names({"5": "Inlet"})
        result = enrich_alarm_event(event, threshold_config=config, channel_names=names)
        assert result.message == "Custom message"
        assert result.sensor_channel == 5
        assert result.sensor_name == "Inlet"
        assert result.threshold_trip == 40.0


class TestEnrichedAlarmDataFrozen:
    """EnrichedAlarmData is a frozen dataclass."""

    def test_is_frozen(self) -> None:
        data = EnrichedAlarmData(
            alarm_type="high_temperature",
            message="test",
            sensor_channel=None,
            sensor_name=None,
            threshold_trip=None,
            threshold_rtn=None,
            has_sensor_error=False,
        )
        with pytest.raises(AttributeError):
            data.alarm_type = "other"  # type: ignore[misc]
