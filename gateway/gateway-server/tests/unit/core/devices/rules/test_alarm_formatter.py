# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for AlarmMessageFormatter, the generic wording of a threshold alarm.

A threshold is one channel's reading against a trip and a return level; the
alarm is named after the channel and its cause.
"""

from collections.abc import Callable
from typing import Any

import pytest

from src.core.alarms.use_cases.alarm_manager import AlarmMessageFormatter

pytestmark = pytest.mark.unit


def _names(channels: dict[int, str]) -> Callable[[int], str | None]:
    """How a device names its channels, as a threshold source answers."""
    return channels.get


def _threshold(alarm_id: Any = 0, channel: Any = 0) -> dict[str, Any]:
    return {"alarm_id": alarm_id, "channel": channel, "threshold_trip": 40.0, "threshold_rtn": 38.0}


class TestFormatMessageWithChannelNames:
    """With the device's channel names, the alarm is named after its channel."""

    @pytest.mark.parametrize(
        ("causality", "expected"),
        [
            ("threshold", "Inlet threshold alarm"),
            ("rate", "Inlet rate-of-change alarm"),
            ("both", "Inlet threshold and rate-of-change alarm"),
            ("sensor_error", "Sensor error: Inlet"),
            ("something_else", "Inlet alarm"),
        ],
    )
    def test_each_cause(self, causality: str, expected: str) -> None:
        result = AlarmMessageFormatter.format_message(causality, _threshold(channel=2), _names({2: "Inlet"}))
        assert result == expected

    def test_a_channel_the_device_does_not_name_takes_its_generic_name(self) -> None:
        result = AlarmMessageFormatter.format_message("threshold", _threshold(channel=5), _names({}))
        assert result == "Sensor 5 threshold alarm"

    def test_names_that_cannot_be_read_use_the_generic_name(self) -> None:
        def unreadable(_channel: int) -> str | None:
            raise KeyError("channels")

        result = AlarmMessageFormatter.format_message("threshold", _threshold(channel=0), unreadable)
        assert result == "Sensor 0 threshold alarm"


class TestFormatMessageWithoutChannelNames:
    """Without the device's channel names."""

    def test_the_channel_takes_its_generic_name(self) -> None:
        result = AlarmMessageFormatter.format_message("threshold", _threshold(channel=0), None)
        assert result == "Sensor 0 threshold alarm"

    def test_no_channel_names_the_alarm_by_its_id(self) -> None:
        result = AlarmMessageFormatter.format_message("rate", {"alarm_id": 10}, None)
        assert result == "Alarm 10 rate-of-change alarm"

    def test_no_alarm_id_and_no_channel(self) -> None:
        result = AlarmMessageFormatter.format_message("threshold", {}, None)
        assert result == "Alarm ? threshold alarm"

    def test_sensor_error_with_no_channel(self) -> None:
        result = AlarmMessageFormatter.format_message("sensor_error", {"alarm_id": 5}, None)
        assert result == "Sensor error: None"
