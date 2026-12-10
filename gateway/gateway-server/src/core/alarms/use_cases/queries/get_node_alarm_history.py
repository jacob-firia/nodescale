# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Get paginated, sorted alarm history for a single node.

Merges per-manager alarm history, applies optional status filter,
sorts by the requested field, and paginates.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.core.alarms.boards import threshold_readings
from src.core.alarms.use_cases.alarm_domain import compute_alarm_status_from_dict, get_merged_alarm_history
from src.core.alarms.use_cases.queries.build_alarm_detail import build_alarm_detail
from src.core.alarms.use_cases.schemas.alarm_detail_model import alarm_history_response_model

if TYPE_CHECKING:
    from src.core.alarms.use_cases.alarm_manager import AlarmConfigCache, AlarmRegistry
    from src.core.alarms.use_cases.schemas.alarm_responses import AlarmHistoryResponse
    from src.core.devices.node_domain import NodeRegistry


def get_node_alarm_history(
    node_id: str,
    cfg_device_id: str,
    cfg_name: str,
    alarm_registry: AlarmRegistry,
    config_cache: AlarmConfigCache,
    node_registry: NodeRegistry,
    *,
    limit: int = 50,
    offset: int = 0,
    status_filter: str | None = None,
    sort: str = "timestamp",
    order: str = "desc",
) -> AlarmHistoryResponse:
    """Return paginated alarm history for a node.

    Parameters
    ----------
    node_id:
        Node identifier.
    cfg_device_id:
        Device ID from the node config (used for NodeRegistry lookup).
    cfg_name:
        Node display name (used when building alarm details).
    alarm_registry:
        Live alarm registry keyed by node_id.
    config_cache:
        Alarm config cache for threshold labels.
    node_registry:
        Node registry for current temperature readings.
    limit:
        Maximum number of alarms to return.
    offset:
        Number of alarms to skip before returning.
    status_filter:
        Optional status filter: "active", "rtn", or "acknowledged".
    sort:
        Sort field: "timestamp", "sensor", or "status".
    order:
        Sort direction: "asc" or "desc".
    """
    mgr = alarm_registry.get(node_id)
    history: list[dict[str, Any]] = get_merged_alarm_history(mgr) if mgr else []

    if status_filter:
        history = [a for a in history if compute_alarm_status_from_dict(a) == status_filter]

    _sort_alarm_history(history, sort=sort, order=order)

    total = len(history)
    paginated_dicts = history[offset : offset + limit]
    has_more = offset + limit < total

    # The live readings the profile's threshold alarms are measured against
    node = node_registry.get(cfg_device_id)
    temperatures = threshold_readings(node.get_feature_data) if node else None

    formatted_alarms = [
        build_alarm_detail(
            node_id=node_id,
            node_name=cfg_name,
            alarm_dict=alarm_dict,
            temperatures=temperatures,
            threshold_cache=config_cache,
            mac_address=cfg_device_id,
        )
        for alarm_dict in paginated_dicts
    ]

    return alarm_history_response_model()(alarms=formatted_alarms, total=total, has_more=has_more)


_STATUS_PRIORITY = {"active": 5, "rtn": 4, "acknowledged": 3, "cleared": 2, "normal": 1}


def _sort_alarm_history(history: list[dict[str, Any]], *, sort: str, order: str) -> None:
    """Sort alarm history dicts in-place."""
    reverse = order == "desc"
    if sort == "timestamp":
        history.sort(
            key=lambda a: a.get("started_at") or datetime.min.replace(tzinfo=UTC),
            reverse=reverse,
        )
    elif sort == "sensor":
        history.sort(key=lambda a: a.get("sensor_name", ""), reverse=reverse)
    elif sort == "status":
        history.sort(
            key=lambda a: _STATUS_PRIORITY.get(compute_alarm_status_from_dict(a), 0),
            reverse=reverse,
        )
