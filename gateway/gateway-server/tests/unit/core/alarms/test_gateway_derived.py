# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway-derived alarms: the core's ``app`` set, and the single alarms the packs register."""

from __future__ import annotations

import pytest

from src.core.alarms.gateway_derived import (
    gateway_derived_alarms,
    is_gateway_derived_alarm,
    register_gateway_derived_alarms,
    reset_gateway_derived_alarms,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _reset() -> object:
    yield
    reset_gateway_derived_alarms()


def test_the_core_derives_every_app_alarm_and_nothing_else() -> None:
    assert is_gateway_derived_alarm("app", 0)
    assert is_gateway_derived_alarm("app", 1)
    assert not is_gateway_derived_alarm("probeset", 40)


def test_a_registered_alarm_is_derived_and_the_rest_of_its_set_is_not() -> None:
    register_gateway_derived_alarms([("probeset", 40)])

    assert is_gateway_derived_alarm("probeset", 40)
    assert not is_gateway_derived_alarm("probeset", 3)
    assert gateway_derived_alarms() == frozenset({("probeset", 40)})


def test_registering_replaces_and_reset_returns_to_the_core_alone() -> None:
    register_gateway_derived_alarms([("probeset", 40)])
    register_gateway_derived_alarms([("otherset", 2)])
    assert gateway_derived_alarms() == frozenset({("otherset", 2)})

    reset_gateway_derived_alarms()
    assert gateway_derived_alarms() == frozenset()
    assert is_gateway_derived_alarm("app", 0)


@pytest.mark.parametrize("alarm_id", [-1, 64])
def test_an_id_outside_the_alarm_mask_stops_registration(alarm_id: int) -> None:
    with pytest.raises(ValueError, match="0 to 63"):
        register_gateway_derived_alarms([("probeset", alarm_id)])
    assert gateway_derived_alarms() == frozenset()
