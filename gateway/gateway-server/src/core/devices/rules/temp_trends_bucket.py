# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""TempTrendsHourlyBucket — per-channel temperature accumulation for hourly averages."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime


class TempTrendsHourlyBucket:
    """Single hourly bucket accumulating per-channel temperature readings.

    Each sensor channel is tracked independently. Channels with only None
    readings (disconnected sensors) are excluded from the averages.
    """

    def __init__(self, hour_timestamp: datetime):
        self.hour_timestamp = hour_timestamp
        self._sums: dict[int, float] = {}
        self._counts: dict[int, int] = {}

    def update(self, temperatures: list[float | None]) -> None:
        """Accumulate a temperature reading across all channels.

        Args:
            temperatures: Per-channel readings. None values (disconnected
                sensors) are skipped; valid channels are accumulated.
        """
        for idx, value in enumerate(temperatures):
            if value is None:
                continue
            self._sums[idx] = self._sums.get(idx, 0.0) + value
            self._counts[idx] = self._counts.get(idx, 0) + 1

    def to_averages(self) -> dict[int, float]:
        """Return channel_index -> average temperature for this hour.

        Only channels with at least one valid reading are included.
        Averages are rounded to 2 decimal places.
        """
        return {
            idx: round(self._sums[idx] / self._counts[idx], 2)
            for idx in sorted(self._sums)
            if self._counts.get(idx, 0) > 0
        }

    @property
    def channel_count(self) -> int:
        """Number of channels with at least one valid reading."""
        return len(self._sums)

    @property
    def total_readings(self) -> int:
        """Total number of valid readings across all channels."""
        return sum(self._counts.values())
