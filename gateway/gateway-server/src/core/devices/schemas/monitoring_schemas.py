# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Monitoring feature Pydantic schemas."""

from datetime import datetime
from typing import Optional

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel


class TemperatureTrendPoint(CamelModel):
    """Temperature trend data point."""

    hours_ago: int
    max_temp: Optional[float]
    avg_temp: Optional[float]
    min_temp: Optional[float]


class TemperatureStats(CamelModel):
    """Current temperature statistics."""

    max_temp: float
    avg_temp: float
    min_temp: float


class MonitoringTemperatureTrendsResponse(CamelModel):
    """Response for temperature trends endpoint."""

    trend_data: list[TemperatureTrendPoint]
    hours: int
    data_points: int
    current_stats: TemperatureStats | None = Field(
        None,
        description="The latest hour's min, average and max; null when no sensor reported in it",
    )
    timestamp: datetime
