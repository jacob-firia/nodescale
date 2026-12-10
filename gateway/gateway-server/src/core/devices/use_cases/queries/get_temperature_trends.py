# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Temperature trends query — returns per-node trend points for the monitoring dashboard."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from src.core.devices.schemas.monitoring_schemas import (
    MonitoringTemperatureTrendsResponse,
    TemperatureStats,
    TemperatureTrendPoint,
)


def get_temperature_trends_query(
    *,
    hours: int,
    field_summary_window: Any,
) -> MonitoringTemperatureTrendsResponse:
    """Build temperature-trend response from the field-summary ring buffer.

    Args:
        hours: Number of hours of history to include (1-168).
        field_summary_window: Ring-buffer object with a get_all() method
            returning hourly summary buckets.

    Returns:
        MonitoringTemperatureTrendsResponse with trend points and current stats.
    """
    all_buckets = field_summary_window.get_all()
    buckets = all_buckets[-hours:]

    trend_points = [
        TemperatureTrendPoint(
            hours_ago=len(buckets) - 1 - i,
            max_temp=round(b.max_temp, 1) if b.max_temp is not None else None,
            avg_temp=round(b.avg_temp, 1) if b.count > 0 else None,
            min_temp=round(b.min_temp, 1) if b.min_temp is not None else None,
        )
        for i, b in enumerate(buckets)
    ]

    # Current stats from the latest bucket. With no reading in it (no sensors,
    # or none reported this hour) there are no stats: zeros here read as 32 F
    # on a site overview of a site with no temperature sensors.
    latest = buckets[-1] if buckets else None
    current_stats = (
        TemperatureStats(
            max_temp=latest.max_temp,
            min_temp=latest.min_temp,
            avg_temp=latest.avg_temp,
        )
        if latest is not None and latest.count > 0 and latest.max_temp is not None and latest.min_temp is not None
        else None
    )

    return MonitoringTemperatureTrendsResponse(
        trend_data=trend_points,
        hours=hours,
        data_points=len(trend_points),
        current_stats=current_stats,
        timestamp=datetime.now(UTC),
    )
