# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Monitoring response schemas for the application layer."""

from __future__ import annotations

from typing import Optional

from src.core.shared.schemas.camel_model import CamelModel


class SystemMetricsResponse(CamelModel):
    """Gateway system resource usage metrics."""

    cpu_usage: float
    memory_usage: float
    disk_usage: float
    network_latency: Optional[float] = None


# A product whose packs add to the dashboard (``PackServices.dashboard_contributions``)
# serves a subclass of this model that declares their fields, named the same, and
# given in the ``dashboard`` slot of ``PackRegistration.response_models``.
class DashboardStatsResponse(CamelModel):
    """Typed return value for MonitoringService.get_dashboard_stats()."""

    total_nodes: int
    online_nodes: int
    offline_nodes: int
    # In-service devices inside a planned reboot or firmware-install window.
    expected_down_nodes: int = 0
    # Selected devices the operator has taken out of service: left out of the
    # three counts above, and named beside them on screen.
    out_of_service_nodes: int = 0
    # The alarms of the selected devices in alarm scope (``alarm_scope``):
    # annunciated, on a device in service, plus the site's own alarms when
    # nothing is filtered. ``active_alarms`` is the sum of the breakdown.
    active_alarms: int
    alarms_by_severity: dict[str, int]
    system_metrics: SystemMetricsResponse
