# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Critical alarm types: the core's own, and the ones a pack registers (``PackRegistration.critical_alarm_types``)."""

from __future__ import annotations

import pytest

from src.composition.contract import PackRegistration
from src.composition.pack_registries import reset_to
from src.core.alarms.critical_types import CRITICAL_ALARM_TYPES, critical_alarm_types, is_critical_alarm_type
from src.core.alarms.use_cases.alarm_domain import classify_alarm_severity_from_state

pytestmark = pytest.mark.unit

_BUOY = PackRegistration(id="buoy", critical_alarm_types=frozenset({"buoy_leak"}))


def _severity(alarm_type: str) -> str:
    return classify_alarm_severity_from_state(alarm_type=alarm_type, threshold_trip=None, current_value=None)


def test_a_pack_s_critical_type_classifies_as_critical() -> None:
    reset_to([_BUOY])

    assert is_critical_alarm_type("buoy_leak")
    assert _severity("buoy_leak") == "critical"
    assert critical_alarm_types() == CRITICAL_ALARM_TYPES | {"buoy_leak"}


def test_without_the_pack_its_type_is_a_warning() -> None:
    reset_to([])

    assert not is_critical_alarm_type("buoy_leak")
    assert _severity("buoy_leak") == "warning"
    assert critical_alarm_types() == CRITICAL_ALARM_TYPES


@pytest.mark.parametrize("alarm_type", sorted(CRITICAL_ALARM_TYPES))
def test_the_core_s_faults_are_critical_with_no_pack(alarm_type: str) -> None:
    reset_to([])

    assert _severity(alarm_type) == "critical"


def test_a_threshold_alarm_takes_its_magnitude_whatever_its_type() -> None:
    reset_to([_BUOY])

    assert classify_alarm_severity_from_state(alarm_type="buoy_leak", threshold_trip=80.0, current_value=81.0) == "info"
