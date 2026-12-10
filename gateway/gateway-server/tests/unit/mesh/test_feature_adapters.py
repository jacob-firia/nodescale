# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the alarm bitmask reader over raw feature set data."""

from typing import Any

from src.core.alarms.use_cases.alarm_manager import AlarmBitmasks, get_alarm_bitmasks


class TestAlarmBitmasks:
    """Test AlarmBitmasks named tuple."""

    def test_should_create_alarm_bitmasks_with_all_fields(self) -> None:
        """Should create AlarmBitmasks with active, trip, rate, rtn fields."""
        bitmasks = AlarmBitmasks(active=0b1010, trip=0b1000, rate=0b0010, rtn=0b0001)

        assert bitmasks.active == 0b1010
        assert bitmasks.trip == 0b1000
        assert bitmasks.rate == 0b0010
        assert bitmasks.rtn == 0b0001

    def test_should_be_named_tuple(self) -> None:
        """Should be usable as a tuple with named access."""
        bitmasks = AlarmBitmasks(active=1, trip=2, rate=3, rtn=4)

        # Tuple access
        assert bitmasks[0] == 1
        assert bitmasks[1] == 2
        assert bitmasks[2] == 3
        assert bitmasks[3] == 4

        # Named access
        assert bitmasks.active == 1
        assert bitmasks.trip == 2
        assert bitmasks.rate == 3
        assert bitmasks.rtn == 4


class TestAlarmBitmaskReader:
    """Test the alarm bitmask reader."""

    def test_get_alarm_bitmasks_should_return_all_bitmasks(self) -> None:
        """Should return AlarmBitmasks with all four fields."""
        data = {
            "alarms_active": 0b110,
            "alarms_trip": 0b100,
            "alarms_rate": 0b010,
            "alarms_rtn": 0b001,
        }

        bitmasks = get_alarm_bitmasks(data)

        assert isinstance(bitmasks, AlarmBitmasks)
        assert bitmasks.active == 0b110
        assert bitmasks.trip == 0b100
        assert bitmasks.rate == 0b010
        assert bitmasks.rtn == 0b001

    def test_get_alarm_bitmasks_should_default_to_zero(self) -> None:
        """Should return zeros for missing bitmask fields."""
        data: dict[str, Any] = {}

        bitmasks = get_alarm_bitmasks(data)

        assert bitmasks.active == 0
        assert bitmasks.trip == 0
        assert bitmasks.rate == 0
        assert bitmasks.rtn == 0

    def test_get_alarm_bitmasks_should_handle_64bit_values(self) -> None:
        """Should handle full 64-bit bitmask values."""
        max_64bit = 0xFFFFFFFFFFFFFFFF
        data = {
            "alarms_active": max_64bit,
            "alarms_trip": max_64bit,
            "alarms_rate": max_64bit,
            "alarms_rtn": max_64bit,
        }

        bitmasks = get_alarm_bitmasks(data)

        assert bitmasks.active == max_64bit
        assert bitmasks.trip == max_64bit
        assert bitmasks.rate == max_64bit
        assert bitmasks.rtn == max_64bit
