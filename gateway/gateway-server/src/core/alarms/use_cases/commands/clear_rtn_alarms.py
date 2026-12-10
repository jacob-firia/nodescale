# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Clear alarms that have both returned-to-normal and been acknowledged."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.core.alarms.use_cases.alarm_domain import compute_node_status
from src.core.alarms.use_cases.commands._helpers import _get_manager_or_404

if TYPE_CHECKING:
    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
    from src.core.alarms.use_cases.schemas.ack_responses import ClearRtnAlarmsResponse

log = logging.getLogger(__name__)


def clear_rtn_alarms(
    alarm_registry: AlarmRegistry,
    node_id: str,
) -> ClearRtnAlarmsResponse:
    """Clear alarms that have both returned-to-normal and been acknowledged."""
    mgr = _get_manager_or_404(alarm_registry, node_id)

    log.info("Clearing RTN alarms for node %s", node_id)

    to_remove = [alarm for alarm in mgr.active_alarms.values() if alarm.returned_to_normal and alarm.acknowledged]
    for alarm in to_remove:
        mgr._remove_active_alarm(alarm)
    count = len(to_remove)

    from src.core.alarms.use_cases.schemas.ack_responses import (
        ClearRtnAlarmsResponse,
        NodeAlarmCountsBreakdown,
    )

    raw_counts = mgr.get_alarm_counts(node_id)
    new_status = compute_node_status(raw_counts)

    return ClearRtnAlarmsResponse(
        cleared_count=count,
        node_id=node_id,
        new_status=new_status,
        alarm_counts=NodeAlarmCountsBreakdown(
            active_unacknowledged=raw_counts.get("active_unacknowledged", 0),
            active_acknowledged=raw_counts.get("active_acknowledged", 0),
            rtn=raw_counts.get("rtn", 0),
            total=raw_counts.get("total", 0),
            annunciated=raw_counts.get("annunciated", 0),
        ),
    )
