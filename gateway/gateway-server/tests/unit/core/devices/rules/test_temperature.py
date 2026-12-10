# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for temperature rules — filter, stats, primary, aggregate."""

import pytest

from src.core.devices.rules.temperature import (
    aggregate_temperature_stats,
    compute_temperature_stats,
    filter_valid_temperatures,
    get_primary_temperature,
)

pytestmark = pytest.mark.unit


class TestFilterValidTemperatures:
    """Tests for filter_valid_temperatures."""

    def test_empty_list_returns_empty(self) -> None:
        assert filter_valid_temperatures([]) == []

    def test_all_none_returns_empty(self) -> None:
        assert filter_valid_temperatures([None, None, None]) == []

    def test_no_none_returns_all(self) -> None:
        assert filter_valid_temperatures([20.0, 30.0, 40.0]) == [20.0, 30.0, 40.0]

    def test_mixed_filters_none(self) -> None:
        assert filter_valid_temperatures([10.0, None, 30.0, None, 50.0]) == [
            10.0,
            30.0,
            50.0,
        ]

    def test_single_valid_value(self) -> None:
        assert filter_valid_temperatures([42.5]) == [42.5]

    def test_single_none_value(self) -> None:
        assert filter_valid_temperatures([None]) == []


class TestComputeTemperatureStats:
    """Tests for compute_temperature_stats."""

    def test_empty_readings_returns_none_stats(self) -> None:
        stats = compute_temperature_stats([])
        assert stats.min is None
        assert stats.max is None
        assert stats.avg is None

    def test_all_none_returns_none_stats(self) -> None:
        stats = compute_temperature_stats([None, None])
        assert stats.min is None
        assert stats.max is None
        assert stats.avg is None

    def test_valid_readings_computes_stats(self) -> None:
        stats = compute_temperature_stats([20.0, 30.0, 40.0])
        assert stats.min == 20.0
        assert stats.max == 40.0
        assert stats.avg == 30.0

    def test_mixed_readings_filters_none(self) -> None:
        stats = compute_temperature_stats([10.0, None, 50.0])
        assert stats.min == 10.0
        assert stats.max == 50.0
        assert stats.avg == 30.0


class TestGetPrimaryTemperature:
    """Tests for get_primary_temperature (max valid reading)."""

    def test_empty_returns_none(self) -> None:
        assert get_primary_temperature([]) is None

    def test_all_none_returns_none(self) -> None:
        assert get_primary_temperature([None, None]) is None

    def test_single_value(self) -> None:
        assert get_primary_temperature([42.5]) == 42.5

    def test_returns_max_value(self) -> None:
        assert get_primary_temperature([10.0, 50.0, 30.0]) == 50.0

    def test_mixed_with_none_returns_max_valid(self) -> None:
        assert get_primary_temperature([None, 25.0, None, 75.0]) == 75.0


class TestAggregateTemperatureStats:
    """Tests for aggregate_temperature_stats across multiple reading sets."""

    def test_empty_sets_returns_none_stats(self) -> None:
        stats = aggregate_temperature_stats([])
        assert stats.min is None
        assert stats.max is None
        assert stats.avg is None

    def test_single_set(self) -> None:
        stats = aggregate_temperature_stats([[20.0, 30.0, 40.0]])
        assert stats.min == 20.0
        assert stats.max == 40.0
        assert stats.avg == 30.0

    def test_multiple_sets_aggregated(self) -> None:
        stats = aggregate_temperature_stats([[10.0, 20.0], [30.0, 40.0]])
        assert stats.min == 10.0
        assert stats.max == 40.0
        assert stats.avg == 25.0

    def test_sets_with_none_filtered(self) -> None:
        stats = aggregate_temperature_stats([[None, 20.0], [None, 40.0]])
        assert stats.min == 20.0
        assert stats.max == 40.0
        assert stats.avg == 30.0

    def test_all_none_sets_returns_none_stats(self) -> None:
        stats = aggregate_temperature_stats([[None, None], [None]])
        assert stats.min is None
        assert stats.max is None
        assert stats.avg is None
