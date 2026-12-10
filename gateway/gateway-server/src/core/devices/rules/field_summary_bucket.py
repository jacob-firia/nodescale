# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""HourlyBucket — pure accumulation logic for hourly temperature statistics."""

import math
from datetime import datetime
from typing import Any, Optional


class HourlyBucket:
    """Single hourly temperature statistics bucket.

    Accumulates max/min/average temperature across multiple sensor reports
    within a one-hour window. Each ``update()`` call represents one report
    containing multiple channel readings; the per-report average is stored
    so that ``avg_temp`` returns the average-of-averages.
    """

    def __init__(self, hour_timestamp: datetime):
        self.hour_timestamp = hour_timestamp
        self.max_temp: Optional[float] = None
        self.min_temp: Optional[float] = None
        self.sum_temp: float = 0.0
        self.count: int = 0

    def update(self, temps: list[float]) -> None:
        """Update bucket with new temperature readings.

        Filters out invalid values (None, NaN, inf) and updates
        max/min/average statistics for this hour.
        """
        valid_temps = [t for t in temps if t is not None and not (isinstance(t, float) and (t != t or math.isinf(t)))]

        if not valid_temps:
            return

        report_max = max(valid_temps)
        report_min = min(valid_temps)
        report_avg = sum(valid_temps) / len(valid_temps)

        if self.max_temp is None or report_max > self.max_temp:
            self.max_temp = report_max

        if self.min_temp is None or report_min < self.min_temp:
            self.min_temp = report_min

        self.sum_temp += report_avg
        self.count += 1

    @property
    def avg_temp(self) -> float:
        """Calculate average temperature for this hour."""
        if self.count == 0:
            return 0.0
        return self.sum_temp / self.count

    def to_dict(self, hours_ago: int) -> dict[str, Any]:
        """Export bucket as dictionary."""
        return {
            "hours_ago": hours_ago,
            "max_temp": round(self.max_temp, 1) if self.max_temp is not None else None,
            "min_temp": round(self.min_temp, 1) if self.min_temp is not None else None,
            "avg_temp": round(self.avg_temp, 1) if self.count > 0 else None,
        }
