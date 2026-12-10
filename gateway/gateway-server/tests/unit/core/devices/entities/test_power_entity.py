# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for PowerEntity."""

from typing import Any

import pytest

from src.core.devices.entities.power_entity import (
    BATTERY_VOLTAGE_ABSENT_THRESHOLD,
    PowerEntity,
    compute_effective_bat_soc,
)

pytestmark = pytest.mark.unit


def _full_pwr_data() -> dict[str, Any]:
    """Return a complete pwr feature-set dict with camelCase keys."""
    return {
        "vIn": 18.5,
        "iIn": 1.2,
        "vBat": 26.4,
        "iBat": 0.95,
        "tmpBat": 28.0,
        "batSoc": 72,
        # A device's charging readings ride the same set; the entity reads none of them.
        "chgStat": 3,
        "faults": 0,
    }


class TestPowerEntity:
    """Tests for PowerEntity frozen dataclass."""

    def test_full_valid_data(self) -> None:
        """The generic readings are read; the charging readings are left to a pack."""
        data = _full_pwr_data()
        entity = PowerEntity.from_feature_data(data)

        assert entity.v_in == 18.5
        assert entity.i_in == 1.2
        assert entity.v_bat == 26.4
        assert entity.i_bat == 0.95
        assert entity.tmp_bat == 28.0
        assert entity.bat_soc == 72
        assert not hasattr(entity, "chg_stat")

        assert entity.is_low_battery is False
        assert entity.input_power_watts == pytest.approx(18.5 * 1.2)
        assert entity.battery_power_watts == pytest.approx(26.4 * 0.95)

    def test_empty_dict_safe_defaults(self) -> None:
        """An empty dict produces safe defaults -- no KeyError."""
        entity = PowerEntity.from_feature_data({})

        assert entity.v_in == 0.0
        assert entity.i_in == 0.0
        assert entity.v_bat == 0.0
        assert entity.i_bat == 0.0
        assert entity.tmp_bat == 0.0
        assert entity.bat_soc == 0

        # bat_soc=0 < 20 → low battery
        assert entity.is_low_battery is True

    def test_low_battery_threshold(self) -> None:
        """bat_soc < 20 → low; 20 → not low; 100 → not low."""
        data = _full_pwr_data()

        data["batSoc"] = 19
        assert PowerEntity.from_feature_data(data).is_low_battery is True

        data["batSoc"] = 20
        assert PowerEntity.from_feature_data(data).is_low_battery is False

        data["batSoc"] = 100
        assert PowerEntity.from_feature_data(data).is_low_battery is False

    def test_negative_battery_current(self) -> None:
        """battery_power_watts uses abs(i_bat) for discharging current."""
        data = _full_pwr_data()
        data["iBat"] = -1.5
        data["vBat"] = 25.0
        entity = PowerEntity.from_feature_data(data)

        assert entity.battery_power_watts == pytest.approx(25.0 * 1.5)

    def test_effective_bat_soc_normal(self) -> None:
        """Normal voltage → effective SoC equals raw SoC."""
        data = _full_pwr_data()
        data["batSoc"] = 85
        data["vBat"] = 26.4
        entity = PowerEntity.from_feature_data(data)
        assert entity.effective_bat_soc == 85

    def test_effective_bat_soc_absent_battery(self) -> None:
        """Voltage below threshold → effective SoC overridden to 0."""
        data = _full_pwr_data()
        data["batSoc"] = 85
        data["vBat"] = 0.3  # below 0.5V threshold
        entity = PowerEntity.from_feature_data(data)
        assert entity.effective_bat_soc == 0

    def test_effective_bat_soc_not_measured(self) -> None:
        """batSoc 255 means nothing on the node measures a battery → None, not 0.

        The node also leaves vBat at 0 V, which on its own would read as a
        disconnected pack; "not measured" has to win over that.
        """
        data = _full_pwr_data()
        data["batSoc"] = 255
        data["vBat"] = 0.0
        entity = PowerEntity.from_feature_data(data)
        assert entity.effective_bat_soc is None

    def test_effective_bat_soc_boundary(self) -> None:
        """Voltage exactly at threshold → not overridden (>= is fine)."""
        data = _full_pwr_data()
        data["batSoc"] = 50
        data["vBat"] = BATTERY_VOLTAGE_ABSENT_THRESHOLD
        entity = PowerEntity.from_feature_data(data)
        assert entity.effective_bat_soc == 50

    def test_effective_bat_soc_zero_voltage(self) -> None:
        """Zero voltage → battery absent, SoC overridden to 0."""
        data = _full_pwr_data()
        data["batSoc"] = 100
        data["vBat"] = 0.0
        entity = PowerEntity.from_feature_data(data)
        assert entity.effective_bat_soc == 0

    def test_frozen_immutability(self) -> None:
        """Frozen dataclass rejects attribute mutation."""
        entity = PowerEntity.from_feature_data(_full_pwr_data())

        with pytest.raises(AttributeError):
            entity.v_in = 999.0  # type: ignore[misc]


class TestComputeEffectiveBatSoc:
    """Tests for the standalone compute_effective_bat_soc function."""

    def test_none_soc_returns_none(self) -> None:
        assert compute_effective_bat_soc(None, 26.0) is None

    def test_none_voltage_returns_raw_soc(self) -> None:
        assert compute_effective_bat_soc(72, None) == 72

    def test_both_none_returns_none(self) -> None:
        assert compute_effective_bat_soc(None, None) is None

    def test_normal_voltage_returns_raw_soc(self) -> None:
        assert compute_effective_bat_soc(85, 26.4) == 85

    def test_low_voltage_returns_zero(self) -> None:
        assert compute_effective_bat_soc(85, 0.3) == 0

    def test_zero_voltage_returns_zero(self) -> None:
        assert compute_effective_bat_soc(100, 0.0) == 0

    def test_at_threshold_returns_raw(self) -> None:
        assert compute_effective_bat_soc(50, BATTERY_VOLTAGE_ABSENT_THRESHOLD) == 50

    def test_just_below_threshold_returns_zero(self) -> None:
        assert compute_effective_bat_soc(50, BATTERY_VOLTAGE_ABSENT_THRESHOLD - 0.01) == 0
