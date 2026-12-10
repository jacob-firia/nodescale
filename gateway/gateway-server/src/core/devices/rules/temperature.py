# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Temperature computation rules.

Pure functions for filtering, computing stats, and aggregating
temperature sensor readings. No external dependencies.
"""

from __future__ import annotations

from typing import Optional

from src.core.devices import TemperatureStats


def filter_valid_temperatures(readings: list[Optional[float]]) -> list[float]:
    """Filter out None values (disconnected sensors).

    Args:
        readings: Raw sensor readings, may contain None for disconnected sensors.

    Returns:
        List of valid float readings with None values removed.
    """
    return [r for r in readings if r is not None]


def compute_temperature_stats(readings: list[Optional[float]]) -> TemperatureStats:
    """Compute min/max/avg, filtering None first.

    Delegates to TemperatureStats.from_readings for the actual computation.

    Args:
        readings: Raw sensor readings, may contain None.

    Returns:
        TemperatureStats with computed values, or all-None if no valid data.
    """
    return TemperatureStats.from_readings(readings)


def get_primary_temperature(readings: list[Optional[float]]) -> Optional[float]:
    """Get max valid temperature.

    Args:
        readings: Raw sensor readings, may contain None.

    Returns:
        The maximum valid temperature, or None if no valid readings.
    """
    valid = filter_valid_temperatures(readings)
    if not valid:
        return None
    return max(valid)


def aggregate_temperature_stats(
    readings_sets: list[list[Optional[float]]],
) -> TemperatureStats:
    """Aggregate stats across multiple reading sets (fleet-level).

    Flattens all reading sets into one list, then computes stats.

    Args:
        readings_sets: List of per-device reading lists.

    Returns:
        TemperatureStats aggregated across all devices.
    """
    all_readings: list[Optional[float]] = []
    for readings in readings_sets:
        all_readings.extend(readings)
    return TemperatureStats.from_readings(all_readings)
