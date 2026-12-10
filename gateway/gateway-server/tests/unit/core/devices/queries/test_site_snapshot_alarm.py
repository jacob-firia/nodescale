# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""An alarm in the site snapshot carries the alarm list's own tier.

The snapshot is what an agent reads; the alarm list is what the console shows.
A learned set's bit takes the tier its application's spec gave it, so the
snapshot must not reclassify an alarm from its type alone.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.core.alarms.learned_alarms import LEARNED_ALARMS, LearnedAlarmView, LearnedBit
from src.core.alarms.use_cases.queries.build_alarm_detail import build_alarm_detail
from src.core.devices.use_cases.queries.get_site_snapshot import _snapshot_alarm

pytestmark = pytest.mark.unit


def test_a_learned_bit_keeps_its_spec_tier_in_the_snapshot() -> None:
    LEARNED_ALARMS.record(
        "node-1",
        [
            LearnedAlarmView(
                set_name="climate",
                label="Climate",
                active="faults",
                rtn=None,
                ack=None,
                state=None,
                bits={2: LearnedBit("Sensor board absent", "critical")},
            )
        ],
    )
    try:
        detail = build_alarm_detail(
            node_id="node-1",
            node_name="Node 1",
            mac_address="node-1",
            alarm_dict={
                "id": "uuid-1",
                "alarm_id": 2,
                "started_at": datetime(2026, 11, 13, 10, 0, tzinfo=UTC),
                "returned_to_normal": False,
                "acknowledged": False,
                "alarm_type": "app_alarm",
                "feature_set": "climate",
                "message": "Sensor board absent",
            },
        )
    finally:
        LEARNED_ALARMS.reset()
    assert detail.severity == "critical"  # an app_alarm's type alone would say warning
    assert _snapshot_alarm(detail).severity == "critical"
