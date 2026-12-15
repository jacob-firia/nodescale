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


@pytest.fixture
def probe_catalog() -> object:
    """A board whose firmware reports slots 0 to 7 and names bit 12 too."""
    from src.core.alarms.catalog import AlarmCatalogEntry, register_alarm_catalogs, reset_alarm_catalogs

    register_alarm_catalogs([AlarmCatalogEntry(feature_set="probeset", count=8, messages={12: "a firmware alarm"})])
    yield
    reset_alarm_catalogs()


@pytest.mark.parametrize("alarm_id", [0, 7, 12])
def test_a_firmware_alarm_bit_cannot_be_derived(probe_catalog: object, alarm_id: int) -> None:
    with pytest.raises(ValueError, match="the firmware reports that alarm bit"):
        register_gateway_derived_alarms([("probeset", alarm_id)])
    assert gateway_derived_alarms() == frozenset()


def test_an_id_the_firmware_does_not_report_can_be_derived(probe_catalog: object) -> None:
    register_gateway_derived_alarms([("probeset", 40)])
    assert is_gateway_derived_alarm("probeset", 40)
