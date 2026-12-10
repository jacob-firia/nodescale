# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for TempTrendsRegistry — per-device temperature time-series management."""

from datetime import UTC, datetime, timedelta

import pytest

from src.core.devices.use_cases.temp_trends_registry import TempTrendsRegistry

pytestmark = pytest.mark.unit


def _now() -> datetime:
    return datetime.now(UTC)


class TestTempTrendsRegistryRecord:
    """Tests for TempTrendsRegistry record and window management."""

    def test_record_creates_window_on_first_call(self) -> None:
        """First recording for a device lazily creates its window."""
        registry = TempTrendsRegistry(window_size=24)

        registry.record("device-a", [25.0, 30.0], _now())

        assert registry.device_count == 1
        window = registry.get_device_window("device-a")
        assert window is not None

    def test_record_reuses_existing_window(self) -> None:
        """Subsequent recordings reuse the same window."""
        registry = TempTrendsRegistry(window_size=24)
        ts = _now()

        registry.record("device-a", [25.0], ts)
        registry.record("device-a", [30.0], ts)

        assert registry.device_count == 1
        window = registry.get_device_window("device-a")
        assert window is not None
        bucket = window.get_bucket(ts)
        assert bucket is not None
        assert bucket.total_readings == 2

    def test_separate_devices_have_separate_windows(self) -> None:
        """Each device gets its own isolated window."""
        registry = TempTrendsRegistry(window_size=24)
        ts = _now()

        registry.record("device-a", [25.0], ts)
        registry.record("device-b", [30.0], ts)

        assert registry.device_count == 2
        window_a = registry.get_device_window("device-a")
        window_b = registry.get_device_window("device-b")
        assert window_a is not None
        assert window_b is not None

    def test_skips_empty_temperature_list(self) -> None:
        """Empty temperature list is silently skipped."""
        registry = TempTrendsRegistry(window_size=24)

        registry.record("device-a", [], _now())

        assert registry.device_count == 0

    def test_skips_all_none_temperatures(self) -> None:
        """All-None temperature list is silently skipped."""
        registry = TempTrendsRegistry(window_size=24)

        registry.record("device-a", [None, None, None], _now())

        assert registry.device_count == 0

    def test_get_device_window_returns_none_for_unknown(self) -> None:
        """Unknown device ID returns None."""
        registry = TempTrendsRegistry(window_size=24)
        assert registry.get_device_window("nonexistent") is None


class TestTempTrendsRegistryGetTrends:
    """Tests for TempTrendsRegistry.get_trends — hourly averages per channel."""

    def test_trends_for_unknown_device_returns_empty(self) -> None:
        """Unknown device returns empty trends dict."""
        registry = TempTrendsRegistry(window_size=24)

        trends = registry.get_trends("unknown", period_hours=12)
        assert trends == {}

    def test_single_hour_single_reading(self) -> None:
        """One reading in one hour produces one-element list per channel."""
        registry = TempTrendsRegistry(window_size=24)
        ts = _now()

        registry.record("device-a", [25.0, 30.0], ts)

        trends = registry.get_trends("device-a", period_hours=12)
        assert 0 in trends
        assert 1 in trends
        assert trends[0] == [25.0]
        assert trends[1] == [30.0]

    def test_multiple_readings_same_hour_averaged(self) -> None:
        """Multiple readings in the same hour are averaged."""
        registry = TempTrendsRegistry(window_size=24)
        ts = _now()

        registry.record("device-a", [20.0, 30.0], ts)
        registry.record("device-a", [24.0, 36.0], ts)

        trends = registry.get_trends("device-a", period_hours=12)
        assert trends[0] == [22.0]  # (20 + 24) / 2
        assert trends[1] == [33.0]  # (30 + 36) / 2

    def test_multiple_hours_produce_multiple_entries(self) -> None:
        """Readings in different hours produce separate entries per channel."""
        registry = TempTrendsRegistry(window_size=24)
        now = _now()
        base = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)

        registry.record("device-a", [20.0], base)
        registry.record("device-a", [25.0], base + timedelta(hours=1))
        registry.record("device-a", [30.0], base + timedelta(hours=2))

        trends = registry.get_trends("device-a", period_hours=24)
        assert 0 in trends
        assert len(trends[0]) == 3
        assert trends[0] == [20.0, 25.0, 30.0]

    def test_period_hours_limits_data(self) -> None:
        """Requesting fewer hours than available truncates to most recent."""
        registry = TempTrendsRegistry(window_size=24)
        now = _now()
        base = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=3)

        # Record 4 hours of data
        for i in range(4):
            registry.record("device-a", [float(i * 10)], base + timedelta(hours=i))

        # Request only last 2 hours
        trends = registry.get_trends("device-a", period_hours=2)
        assert 0 in trends
        # Should only have the last 2 hours' worth of data
        assert len(trends[0]) == 2
        assert trends[0] == [20.0, 30.0]

    def test_none_channels_excluded_from_trends(self) -> None:
        """Channels with only None readings are excluded."""
        registry = TempTrendsRegistry(window_size=24)
        ts = _now()

        registry.record("device-a", [25.0, None, 35.0], ts)

        trends = registry.get_trends("device-a", period_hours=12)
        assert 0 in trends
        assert 2 in trends
        assert 1 not in trends


class TestTempTrendsRegistryGetReports:
    """Tests for TempTrendsRegistry.get_reports — raw readings."""

    def test_reports_for_unknown_device_returns_empty(self) -> None:
        """Unknown device returns empty reports list."""
        registry = TempTrendsRegistry(window_size=24)

        reports = registry.get_reports("unknown")
        assert reports == []

    def test_single_report_returned(self) -> None:
        """Single reading produces one report."""
        registry = TempTrendsRegistry(window_size=24)
        ts = _now()

        registry.record("device-a", [25.0, 30.0], ts)

        reports = registry.get_reports("device-a")
        assert len(reports) == 1
        report_ts, report_temps = reports[0]
        assert report_ts == ts
        assert len(report_temps) == 2

    def test_multiple_reports_in_order(self) -> None:
        """Multiple reports are returned in chronological order."""
        registry = TempTrendsRegistry(window_size=24)
        base = _now()
        ts1 = base
        ts2 = base + timedelta(minutes=5)
        ts3 = base + timedelta(minutes=10)

        registry.record("device-a", [25.0], ts1)
        registry.record("device-a", [30.0], ts2)
        registry.record("device-a", [35.0], ts3)

        reports = registry.get_reports("device-a")
        assert len(reports) == 3
        assert reports[0][0] == ts1
        assert reports[1][0] == ts2
        assert reports[2][0] == ts3

    def test_max_count_limits_reports(self) -> None:
        """max_count parameter limits the number of reports returned."""
        registry = TempTrendsRegistry(window_size=24)
        base = _now()

        for i in range(10):
            registry.record(
                "device-a",
                [float(i)],
                base + timedelta(seconds=i),
            )

        reports = registry.get_reports("device-a", max_count=3)
        assert len(reports) == 3
        # Should be the most recent 3
        assert reports[0][1][0] == 7.0
        assert reports[1][1][0] == 8.0
        assert reports[2][1][0] == 9.0

    def test_none_values_stored_as_nan_in_reports(self) -> None:
        """None temperature channels are stored as NaN in raw reports."""
        import math

        registry = TempTrendsRegistry(window_size=24)
        ts = _now()

        registry.record("device-a", [25.0, None, 35.0], ts)

        reports = registry.get_reports("device-a")
        assert len(reports) == 1
        _, temps = reports[0]
        assert temps[0] == 25.0
        assert math.isnan(temps[1])
        assert temps[2] == 35.0

    def test_reports_bounded_by_max_capacity(self) -> None:
        """Reports deque is bounded (oldest evicted when full)."""
        registry = TempTrendsRegistry(window_size=24)
        base = _now()

        # The internal capacity is 100 — fill beyond that
        for i in range(110):
            registry.record(
                "device-a",
                [float(i)],
                base + timedelta(seconds=i),
            )

        reports = registry.get_reports("device-a", max_count=200)
        # Bounded to 100
        assert len(reports) == 100
        # Oldest should be reading #10 (0-9 evicted)
        assert reports[0][1][0] == 10.0
