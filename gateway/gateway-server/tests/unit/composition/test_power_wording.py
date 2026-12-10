# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What a pack gives the core's power readings: the heater modes' labels
(``power_wording``) and the power status fields its hardware fills
(``power_status_fields``).

These tests compose a pack made up here, never a product's.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import Field

from src.composition.contract import PackRegistration
from src.composition.pack_registries import reset_to
from src.core.devices.rules.power_wording import POWER_WORDING
from src.core.devices.schemas.base import NodeLiveStatus, PowerStatus
from src.core.devices.schemas.node import NodeDetail
from src.core.devices.use_cases.queries.build_node_detail import build_power_status

pytestmark = pytest.mark.unit

_PWR = {"vIn": 12.0, "iIn": 0.5, "vBat": 3.7, "iBat": -0.25, "tmpBat": 21.0, "batSoc": 80, "chgStat": 3}


@pytest.fixture(autouse=True)
def _restore() -> Any:
    yield
    reset_to([])


# The heater modes.


def test_the_core_labels_no_heater_mode() -> None:
    reset_to([])
    assert [POWER_WORDING.heater_mode_label(mode) for mode in range(4)] == ["Unknown"] * 4


def test_a_packs_labels_name_its_modes_and_leave_the_rest_unknown() -> None:
    reset_to([PackRegistration(id="mains", heater_mode_labels={1: "Mains only", 9: "Boost"})])
    assert [POWER_WORDING.heater_mode_label(mode) for mode in (0, 1, 9)] == ["Unknown", "Mains only", "Boost"]


def test_two_packs_labelling_one_mode_stop_startup() -> None:
    first = PackRegistration(id="first", heater_mode_labels={1: "One"})
    second = PackRegistration(id="second", heater_mode_labels={1: "Other"})
    with pytest.raises(ValueError, match=r"heater mode\(s\) \[1\]"):
        reset_to([first, second])


# The power status.


def test_without_a_builder_the_core_fills_the_generic_reading_alone() -> None:
    reset_to([])
    status = build_power_status(_PWR)

    assert status is not None
    assert (status.v_in, status.i_in, status.v_bat, status.i_bat, status.tmp_bat, status.bat_soc) == (
        12.0,
        0.5,
        3.7,
        -0.25,
        21.0,
        80,
    )
    assert (status.input_power_watts, status.battery_power_watts) == (6.0, 0.93)
    # The raw charging state is on the wire, but only a pack serves what it means.
    filled = status.model_dump(exclude_none=True, by_alias=False)
    assert set(filled) == {
        "v_in",
        "i_in",
        "v_bat",
        "i_bat",
        "tmp_bat",
        "bat_soc",
        "input_power_watts",
        "battery_power_watts",
    }


class PackPowerStatus(PowerStatus):
    """A pack's power status: the core's reading and a state of the pack's own."""

    chg_stat: int | None = Field(None, description="The pack's own state")
    is_charging: bool | None = None


class PackNodeLiveStatus(NodeLiveStatus):
    power: PackPowerStatus | None = Field(None, description="The pack's power status")


class PackNodeDetail(NodeDetail):
    status: PackNodeLiveStatus


def _power_pack(builder: Any) -> PackRegistration:
    return PackRegistration(
        id="power-pack",
        power_status_fields=builder,
        response_models={"power_status": PackPowerStatus, "node_detail": PackNodeDetail},
    )


def test_a_packs_builder_fills_its_own_model_over_the_cores_reading() -> None:
    seen: list[Any] = []

    def builder(pwr: Any) -> dict[str, Any]:
        seen.append(pwr)
        return {"chg_stat": pwr["chgStat"], "is_charging": True, "bat_soc": 79}

    reset_to([_power_pack(builder)])
    status = build_power_status(_PWR)

    assert seen == [_PWR]
    assert type(status) is PackPowerStatus
    assert (status.chg_stat, status.is_charging, status.bat_soc, status.v_bat) == (3, True, 79, 3.7)
    # The pack's detail model takes it at status.power and serves the pack's fields.
    served = PackNodeLiveStatus.model_validate({"online": True, "power": status}).model_dump(by_alias=True)
    assert served["power"]["chgStat"] == 3


def test_a_detail_model_that_does_not_nest_the_power_model_stops_startup() -> None:
    pack = PackRegistration(id="power-pack", response_models={"power_status": PackPowerStatus})
    with pytest.raises(ValueError, match=r"NodeDetail serves PowerStatus at status.power, not .* PackPowerStatus"):
        reset_to([pack])


def test_without_a_pack_the_cores_power_status_has_no_pack_field() -> None:
    reset_to([])
    assert not hasattr(build_power_status(_PWR), "chg_stat")


def test_a_builder_filling_a_field_its_model_lacks_is_refused() -> None:
    reset_to([_power_pack(lambda _pwr: {"warp_factor": 9})])
    with pytest.raises(ValueError, match=r"PackPowerStatus does not declare: \['warp_factor'\]"):
        build_power_status(_PWR)


def test_two_packs_giving_a_builder_stop_startup() -> None:
    first = PackRegistration(id="first", power_status_fields=lambda _pwr: {})
    second = PackRegistration(id="second", power_status_fields=lambda _pwr: {})
    with pytest.raises(ValueError, match=r"\['first', 'second'\]"):
        reset_to([first, second])


def test_no_readings_is_no_power_status() -> None:
    reset_to([_power_pack(lambda _pwr: {"chg_stat": 1})])
    assert build_power_status({}) is None
