# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for TemperatureStats frozen dataclass and from_readings classmethod."""

from dataclasses import FrozenInstanceError

import pytest

from src.core.devices import TemperatureStats

pytestmark = pytest.mark.unit


class TestTemperatureStats:
    """Tests for TemperatureStats frozen dataclass and from_readings classmethod."""

    def test_creates_valid_stats(self) -> None:
        stats = TemperatureStats(min=20.0, max=85.0, avg=52.5)
        assert stats.min == 20.0
        assert stats.max == 85.0
        assert stats.avg == 52.5

    def test_is_frozen(self) -> None:
        stats = TemperatureStats(min=20.0, max=85.0, avg=52.5)
        with pytest.raises(FrozenInstanceError):
            stats.min = 0.0  # type: ignore[misc]

    def test_from_readings_computes_correctly(self) -> None:
        stats = TemperatureStats.from_readings([20.0, 30.0, 40.0])
        assert stats.min == 20.0
        assert stats.max == 40.0
        assert stats.avg == 30.0

    def test_from_readings_empty_list_returns_none_stats(self) -> None:
        stats = TemperatureStats.from_readings([])
        assert stats.min is None
        assert stats.max is None
        assert stats.avg is None

    def test_from_readings_filters_none_values(self) -> None:
        stats = TemperatureStats.from_readings([10.0, None, 30.0, None, 50.0])
        assert stats.min == 10.0
        assert stats.max == 50.0
        assert stats.avg == 30.0

    def test_from_readings_all_none_returns_none_stats(self) -> None:
        stats = TemperatureStats.from_readings([None, None, None])
        assert stats.min is None
        assert stats.max is None
        assert stats.avg is None

    def test_from_readings_single_value(self) -> None:
        stats = TemperatureStats.from_readings([42.5])
        assert stats.min == 42.5
        assert stats.max == 42.5
        assert stats.avg == 42.5
