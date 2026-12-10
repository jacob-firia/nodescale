# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""One alarm as the gateway reports it outward: its ids, label, tier, state and times.

Every wire that reports alarm transitions (the telemetry rail's ``alarm_event`` line, the
outbound connector's alarm record) starts from ``alarm_record``, so they never disagree about
an alarm. Each wire adds its own fields and keeps its own names on top.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from src.core.alarms.use_cases.alarm_domain import classify_alarm_severity_from_state


def utc_iso(value: datetime | None) -> str | None:
    """ISO-8601 with an offset, or None. Gateway times are UTC; one that has lost its zone is
    stamped UTC so a reader can never take it for local time."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def occurrence_severity(alarm: Any) -> str:
    """The tier of the alarm's current occurrence (``critical``, ``warning`` or ``info``).

    A threshold alarm is classified at the value it tripped at, so its clear and its
    acknowledgement carry the tier it opened with. A learned set's alarm and a board's alarm
    take the tier their spec or catalog gives the bit.
    """
    return classify_alarm_severity_from_state(
        alarm_type=alarm.alarm_type,
        threshold_trip=alarm.threshold_trip,
        current_value=alarm.trip_value,
        alarm=alarm,
    )


def alarm_record(alarm: Any, severity: str | None) -> dict[str, Any]:
    """The fields every outward wire reports for ``alarm`` (an ``AlarmState``).

    ``severity`` is ``occurrence_severity(alarm)``, passed in so each wire decides what a
    classification that fails costs it: the telemetry line is not sent, the connector sends
    ``null``.

    ``acknowledged`` is true on a return to normal only when the gateway cleared the alarm
    itself (reconciliation with the node, or the offline alarm's auto-clear), after which the
    alarm is gone.
    """
    return {
        "node_id": alarm.node_id,
        "feature_set": alarm.feature_set,
        "alarm_id": int(alarm.alarm_id),
        "alarm_uuid": str(alarm.id),
        "alarm_type": alarm.alarm_type,
        "label": alarm.message,
        "severity": severity,
        "occurrence_count": int(alarm.occurrence_count),
        "started_at": utc_iso(alarm.started_at),
        "tripped_at": utc_iso(alarm.trip_at),
        "returned_to_normal": bool(alarm.returned_to_normal),
        "rtn_at": utc_iso(alarm.rtn_at),
        "acknowledged": bool(alarm.acknowledged),
        "acknowledged_at": utc_iso(alarm.acknowledged_at),
    }
