# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Get combined temperature + alarm history for a node."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.core.alarms.use_cases.schemas.history_responses import NodeHistoryResponse, TemperatureReportResponse


def get_node_history(
    device_id: str, node_id: str, alarm_registry: Any, temp_trends_registry: Any
) -> NodeHistoryResponse:
    """Build a NodeHistoryResponse from temperature trends and alarm history.

    Args:
        device_id: Hardware device ID for retrieving temperature reports.
        node_id: Node identifier for looking up the alarm manager.
        alarm_registry: AlarmRegistry keyed by node_id.
        temp_trends_registry: Registry of per-device temperature trend reports.

    Returns:
        NodeHistoryResponse with temperature reports and serialised alarm events.
    """
    raw_reports = temp_trends_registry.get_reports(device_id, max_count=50)
    reports = [TemperatureReportResponse(temperatures=temps, timestamp=ts) for ts, temps in raw_reports]

    alarm_history: list[Any] = []
    mgr = alarm_registry.get(node_id)
    if mgr:
        # The history holds archived alarms (AlarmState.to_dict plus duration_seconds),
        # whose times are its started_at, rtn_at and the like; there is no single timestamp.
        alarm_history = [
            {key: value.isoformat() if isinstance(value, datetime) else value for key, value in record.items()}
            for record in mgr.alarm_history.get_all()
        ]

    return NodeHistoryResponse(reports=reports, alarm_history=alarm_history)
