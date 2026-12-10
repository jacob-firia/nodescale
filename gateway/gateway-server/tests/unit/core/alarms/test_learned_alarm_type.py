# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A learned set's alarm takes the application alarm type and its bit's tier."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

from src.core.alarms.learned_alarms import APP_ALARM_TYPE, LEARNED_ALARMS, LearnedAlarmView, LearnedBit
from src.core.alarms.use_cases.alarm_domain import classify_alarm_severity_from_state, classify_alarm_type

if TYPE_CHECKING:
    from collections.abc import Iterator


@dataclass(frozen=True)
class _Alarm:
    device_id: str
    feature_set: str
    alarm_id: int


@pytest.fixture(autouse=True)
def climate_on_node_1() -> Iterator[None]:
    LEARNED_ALARMS.record(
        "node-1",
        [
            LearnedAlarmView(
                set_name="climate",
                label="Climate",
                active="faults",
                rtn="cleared",
                ack="seen",
                state=None,
                bits={0: LearnedBit("Fan stalled", "critical"), 3: LearnedBit("Filter due", "info")},
            )
        ],
    )
    yield
    LEARNED_ALARMS.reset()


def test_a_learned_set_s_alarm_is_an_application_alarm() -> None:
    assert classify_alarm_type(feature_set="climate", alarm_id=3, causality="binary") == APP_ALARM_TYPE


def test_a_compiled_board_keeps_its_own_types() -> None:
    assert classify_alarm_type(feature_set="envsns", alarm_id=0, causality="threshold") != APP_ALARM_TYPE
    assert classify_alarm_type(feature_set="nobody", alarm_id=0, causality="binary") == "high_temperature"


@pytest.mark.parametrize(("bit", "tier"), [(0, "critical"), (3, "info"), (9, "warning")])
def test_the_bit_s_tier_is_the_severity(bit: int, tier: str) -> None:
    severity = classify_alarm_severity_from_state(
        alarm_type=APP_ALARM_TYPE,
        threshold_trip=None,
        current_value=None,
        alarm=_Alarm("node-1", "climate", bit),
    )
    assert severity == tier


def test_without_the_alarm_the_type_decides_as_before() -> None:
    assert (
        classify_alarm_severity_from_state(alarm_type=APP_ALARM_TYPE, threshold_trip=None, current_value=None)
        == "warning"
    )
