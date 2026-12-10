# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the alarm bitmask helpers."""

from __future__ import annotations

from src.core.alarms.use_cases.alarm_manager import AlarmBitmasks, get_alarm_bitmasks


class TestGetAlarmBitmasks:
    def test_returns_all_bitmasks(self) -> None:
        data = {
            "alarms_active": 0b1010,
            "alarms_trip": 0b0010,
            "alarms_rate": 0b1000,
            "alarms_rtn": 0b0100,
        }
        bitmasks = get_alarm_bitmasks(data)
        assert bitmasks == AlarmBitmasks(active=0b1010, trip=0b0010, rate=0b1000, rtn=0b0100)

    def test_defaults_to_zero(self) -> None:
        bitmasks = get_alarm_bitmasks({})
        assert bitmasks == AlarmBitmasks(active=0, trip=0, rate=0, rtn=0)

    def test_handles_64bit_values(self) -> None:
        big = 1 << 63
        data = {"alarms_active": big, "alarms_trip": big, "alarms_rate": 0, "alarms_rtn": 0}
        bitmasks = get_alarm_bitmasks(data)
        assert bitmasks.active == big
        assert bitmasks.trip == big
