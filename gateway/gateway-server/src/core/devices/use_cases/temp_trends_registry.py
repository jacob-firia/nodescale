# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Per-device temperature trends registry.

Manages a dict of per-device TimeSeriesWindow[TempTrendsHourlyBucket] instances
with lazy creation. Also stores recent raw readings in a bounded deque for the
node history endpoint.
"""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING, Optional

from src.core.devices.rules.temp_trends_bucket import TempTrendsHourlyBucket
from src.core.shared.time_series.time_series_window import TimeSeriesWindow

if TYPE_CHECKING:
    from datetime import datetime

# Maximum raw temperature reports stored per device (most recent).
_MAX_RAW_REPORTS = 100


class TempTrendsRegistry:
    """Per-device temperature time-series windows with lazy creation.

    Each device gets its own rolling window of hourly buckets (for trend
    averages) plus a bounded deque of recent raw readings (for the history
    endpoint).
    """

    def __init__(self, window_size: int = 24) -> None:
        self._window_size = window_size
        self._windows: dict[str, TimeSeriesWindow[TempTrendsHourlyBucket]] = {}
        self._raw_reports: dict[str, deque[tuple[datetime, list[float]]]] = {}

    def record(
        self,
        device_id: str,
        temperatures: list[float | None],
        current_time: datetime,
    ) -> None:
        """Record a temperature reading for a device.

        Creates the device's window and raw report deque on first call
        (lazy initialization). Skips recording if no valid temperatures.

        Args:
            device_id: Device MAC address or identifier.
            temperatures: Per-channel readings (None for disconnected sensors).
            current_time: Timestamp of the reading.
        """
        if not temperatures:
            return

        # Check if there is at least one non-None value
        valid_temps = [t for t in temperatures if t is not None]
        if not valid_temps:
            return

        # Record into hourly bucket for trend averages
        window = self._windows.get(device_id)
        if window is None:
            window = TimeSeriesWindow(self._window_size, TempTrendsHourlyBucket)
            self._windows[device_id] = window

        bucket = window.get_bucket(current_time)
        if bucket is not None:
            bucket.update(temperatures)

        # Record raw reading for history endpoint
        reports = self._raw_reports.get(device_id)
        if reports is None:
            reports = deque(maxlen=_MAX_RAW_REPORTS)
            self._raw_reports[device_id] = reports

        # StorePort only non-None values as floats for the raw report
        reports.append((current_time, [t if t is not None else float("nan") for t in temperatures]))

    def get_trends(self, device_id: str, period_hours: int) -> dict[int, list[float]]:
        """Get hourly average temperature trends per channel.

        Args:
            device_id: Device MAC address or identifier.
            period_hours: Number of most-recent hours to include.

        Returns:
            Dict mapping channel index to a list of hourly averages
            (oldest first). Missing hours for a channel produce no entry
            in that hour's position; the list length equals the number of
            hours with data for that channel across the requested period.
        """
        window = self._windows.get(device_id)
        if window is None:
            return {}

        buckets = window.get_all()

        # Take only the most recent `period_hours` buckets
        if len(buckets) > period_hours:
            buckets = buckets[-period_hours:]

        # Build channel -> hourly averages list
        result: dict[int, list[float]] = {}
        for bucket in buckets:
            averages = bucket.to_averages()
            for channel_idx, avg in averages.items():
                if channel_idx not in result:
                    result[channel_idx] = []
                result[channel_idx].append(avg)

        return result

    def get_reports(self, device_id: str, max_count: int = 50) -> list[tuple[datetime, list[float]]]:
        """Get recent raw temperature readings.

        Args:
            device_id: Device MAC address or identifier.
            max_count: Maximum number of reports to return.

        Returns:
            List of (timestamp, temperatures) tuples, most recent last.
        """
        reports = self._raw_reports.get(device_id)
        if reports is None:
            return []

        items = list(reports)
        if len(items) > max_count:
            items = items[-max_count:]
        return items

    def get_device_window(self, device_id: str) -> Optional[TimeSeriesWindow[TempTrendsHourlyBucket]]:
        """Get the time-series window for a specific device."""
        return self._windows.get(device_id)

    @property
    def device_count(self) -> int:
        """Number of devices with recorded temperature data."""
        return len(self._windows)

    def remove(self, device_id: str) -> None:
        """Drop all trend data for *device_id* on delete."""
        self._windows.pop(device_id, None)
        self._raw_reports.pop(device_id, None)
