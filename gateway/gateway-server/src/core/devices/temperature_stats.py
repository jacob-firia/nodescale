# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0
"""Temperature statistics value object.

Aggregated sensor reading statistics with a factory constructor that
filters invalid (None) readings before computing min/max/avg.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class TemperatureStats:
    """Aggregated temperature statistics from sensor readings.

    All fields are None when no valid readings are available.
    """

    min: Optional[float]
    max: Optional[float]
    avg: Optional[float]

    @classmethod
    def from_readings(cls, readings: list[Optional[float]]) -> TemperatureStats:
        """Compute stats from a list of sensor readings, filtering None values.

        Args:
            readings: Raw sensor readings (may contain None for disconnected sensors).

        Returns:
            TemperatureStats with computed min/max/avg, or all-None if no valid data.
        """
        valid = [r for r in readings if r is not None]
        if not valid:
            return cls(min=None, max=None, avg=None)
        return cls(
            min=min(valid),
            max=max(valid),
            avg=sum(valid) / len(valid),
        )
