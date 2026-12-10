# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Response models for the node-history alarms endpoint.

Combines per-device temperature reports with the per-node alarm
history — both of which are alarms-context concerns even though the
underlying temperature samples originate from device polling."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.core.shared.schemas.camel_model import CamelModel


class TemperatureReportResponse(CamelModel):
    """One temperature report of a device: its channels' readings at one time."""

    temperatures: list[float]
    timestamp: datetime


class NodeHistoryResponse(CamelModel):
    reports: list[TemperatureReportResponse]
    alarm_history: list[dict[str, Any]]
