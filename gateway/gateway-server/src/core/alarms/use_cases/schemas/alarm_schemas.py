# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Alarm API Pydantic schemas.

This module contains API-specific response schemas for the alarms endpoint.
Core alarm types (AlarmDetail, AlarmType, NodeLocation) are defined in
sibling modules within the same schemas package.
"""

# Re-export canonical types for backwards compatibility
from pydantic import Field

from src.core.alarms.use_cases.schemas.alarm_responses import AlarmDetail  # noqa: F401
from src.core.devices.enums import AlarmType  # noqa: F401
from src.core.devices.schemas.base import NodeLocation  # noqa: F401
from src.core.shared.schemas.camel_model import CamelModel


class AlarmCausalityCounts(CamelModel):
    """Breakdown of alarm counts by causality type."""

    threshold: int = 0
    rate: int = 0
    both: int = 0
    sensor_error: int = 0
    binary: int = 0
    unknown: int = 0


class AlarmCountsResponse(CamelModel):
    """Response for GET /api/alarms/counts endpoint."""

    active_unacknowledged: int = 0
    active_acknowledged: int = 0
    rtn: int = 0
    annunciated: int = Field(
        default=0,
        description=(
            "Alarms demanding attention right now: everything except those that have "
            "returned to normal, acknowledged or not. This is the number a badge, a KPI "
            "tile or a roster column should show. The rtn count is still reported "
            "separately -- those alarms remain in history and on their device's pages, "
            "they are simply not live conditions."
        ),
    )
    total: int = Field(
        default=0,
        description=(
            "Everything on record in scope -- the number of rows the alarm list "
            "shows under its All filter. Includes recovered-and-acknowledged "
            "alarms, which sit in none of the three named buckets, so the "
            "buckets do not sum to this."
        ),
    )
    by_causality: AlarmCausalityCounts = Field(
        default_factory=AlarmCausalityCounts,
        description="Alarm counts broken down by causality type",
    )
