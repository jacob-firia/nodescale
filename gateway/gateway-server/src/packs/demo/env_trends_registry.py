# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Per-device temperature and humidity trends for the environmental sensor.

Two series per device, from the ``envsns`` readings every poll carries: the
recent samples themselves (bounded), which the sensor screen charts, and hourly
averages over the last day, for a longer view. In memory only, like the
device temperature trends: a restart starts the series again.
"""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING

from src.core.devices.rules.temp_trends_bucket import TempTrendsHourlyBucket
from src.core.shared.time_series.time_series_window import TimeSeriesWindow

if TYPE_CHECKING:
    from datetime import datetime

#: Samples kept per device: at the default 5 s poll, the last few minutes.
DEFAULT_MAX_SAMPLES = 120

_TEMPERATURE = 0
_HUMIDITY = 1

EnvSample = tuple["datetime", float | None, float | None]


class EnvTrendsRegistry:
    """Per-device environmental samples and hourly averages, created on first reading."""

    def __init__(self, window_size: int = 24, max_samples: int = DEFAULT_MAX_SAMPLES) -> None:
        self._window_size = window_size
        self._max_samples = max_samples
        self._windows: dict[str, TimeSeriesWindow[TempTrendsHourlyBucket]] = {}
        self._samples: dict[str, deque[EnvSample]] = {}

    def record(self, device_id: str, air_temp: float | None, humidity: float | None, at: datetime) -> None:
        """Add one reading; a reading with neither value is not a sample."""
        if air_temp is None and humidity is None:
            return
        window = self._windows.get(device_id)
        if window is None:
            window = self._windows[device_id] = TimeSeriesWindow(self._window_size, TempTrendsHourlyBucket)
        bucket = window.get_bucket(at)
        if bucket is not None:
            bucket.update([air_temp, humidity])
        samples = self._samples.get(device_id)
        if samples is None:
            samples = self._samples[device_id] = deque(maxlen=self._max_samples)
        samples.append((at, air_temp, humidity))

    def samples(self, device_id: str) -> list[EnvSample]:
        """The recent samples, oldest first."""
        return list(self._samples.get(device_id, ()))

    def hourly(self, device_id: str, hours: int) -> tuple[list[float], list[float]]:
        """Hourly average temperature and humidity over the latest ``hours`` hours, oldest first.

        An hour without a reading of one series contributes nothing to it.
        """
        window = self._windows.get(device_id)
        if window is None:
            return [], []
        temperature: list[float] = []
        humidity: list[float] = []
        for bucket in window.get_all()[-hours:]:
            averages = bucket.to_averages()
            if _TEMPERATURE in averages:
                temperature.append(averages[_TEMPERATURE])
            if _HUMIDITY in averages:
                humidity.append(averages[_HUMIDITY])
        return temperature, humidity

    def remove(self, device_id: str) -> None:
        """Drop a deleted device's series."""
        self._windows.pop(device_id, None)
        self._samples.pop(device_id, None)
