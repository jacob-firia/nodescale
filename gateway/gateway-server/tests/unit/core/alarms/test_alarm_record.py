# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The alarm record every outward wire starts from: a tier per occurrence, times with an offset."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.core.alarms.entities.alarm_state import AlarmState
from src.core.alarms.use_cases.alarm_record import alarm_record, occurrence_severity

pytestmark = pytest.mark.unit


def _threshold_alarm(value: float) -> AlarmState:
    return AlarmState(
        "node-1",
        0,
        "threshold",
        feature_set="envsns",
        alarm_type="high_temperature",
        message="Air temperature high",
        threshold_trip=80.0,
        current_value=value,
    )


def test_a_threshold_alarm_keeps_the_tier_it_tripped_at() -> None:
    alarm = _threshold_alarm(86.0)
    assert occurrence_severity(alarm) == "warning"

    alarm.current_value = 95.0  # the reading climbs while the alarm is open
    alarm.returned_to_normal = True
    assert occurrence_severity(alarm) == "warning"


def test_the_record_carries_ids_state_and_utc_times() -> None:
    alarm = _threshold_alarm(95.0)
    alarm.started_at = alarm.trip_at = datetime(2026, 9, 28, 12, 0)  # noqa: DTZ001 -- a time that lost its zone

    record = alarm_record(alarm, occurrence_severity(alarm))

    assert record == {
        "node_id": "node-1",
        "feature_set": "envsns",
        "alarm_id": 0,
        "alarm_uuid": alarm.id,
        "alarm_type": "high_temperature",
        "label": "Air temperature high",
        "severity": "critical",
        "occurrence_count": 1,
        "started_at": "2026-09-28T12:00:00+00:00",
        "tripped_at": "2026-09-28T12:00:00+00:00",
        "returned_to_normal": False,
        "rtn_at": None,
        "acknowledged": False,
        "acknowledged_at": None,
    }
    assert datetime.fromisoformat(record["started_at"]).tzinfo == UTC
