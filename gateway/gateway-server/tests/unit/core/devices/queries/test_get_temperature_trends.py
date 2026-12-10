# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for get_temperature_trends_query's current statistics."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.core.devices.rules.field_summary_bucket import HourlyBucket
from src.core.devices.use_cases.queries.get_temperature_trends import get_temperature_trends_query

pytestmark = pytest.mark.unit


class _Window:
    def __init__(self, buckets: list[HourlyBucket]) -> None:
        self._buckets = buckets

    def get_all(self) -> list[HourlyBucket]:
        return self._buckets


def _buckets(*reports: list[float] | None) -> list[HourlyBucket]:
    start = datetime(2026, 11, 17, tzinfo=UTC)
    out = []
    for i, temps in enumerate(reports):
        bucket = HourlyBucket(start + timedelta(hours=i))
        if temps is not None:
            bucket.update(temps)
        out.append(bucket)
    return out


def test_current_stats_from_the_latest_hour() -> None:
    result = get_temperature_trends_query(hours=24, field_summary_window=_Window(_buckets([10.0], [20.0, 30.0])))

    assert result.current_stats is not None
    assert result.current_stats.max_temp == 30.0
    assert result.current_stats.min_temp == 20.0
    assert result.current_stats.avg_temp == 25.0


def test_no_sensor_reading_this_hour_is_no_statistic() -> None:
    # A site with no temperature sensors: zeros here read as 32 F on a site overview.
    result = get_temperature_trends_query(hours=24, field_summary_window=_Window(_buckets(None, None)))

    assert result.current_stats is None
    assert all(p.avg_temp is None for p in result.trend_data)


def test_an_empty_window_is_no_statistic() -> None:
    result = get_temperature_trends_query(hours=24, field_summary_window=_Window([]))

    assert result.current_stats is None
    assert result.trend_data == []
