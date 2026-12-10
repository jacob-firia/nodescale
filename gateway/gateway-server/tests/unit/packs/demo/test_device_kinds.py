# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The environmental sensor's device kind reads its air temperature as its one channel."""

from __future__ import annotations

from typing import Any

import pytest

from src.mesh.features_desc import NODE_SET
from src.packs.demo.device_kinds import ENV_SENSOR, env_sensor_temperatures

pytestmark = pytest.mark.unit


def _feature_data(**sets: dict[str, Any]) -> Any:
    return sets.get


def test_the_air_temperature_is_its_one_channel() -> None:
    assert env_sensor_temperatures(_feature_data(envsns={"air_temp": 19.25, "humidity": 40.0})) == [19.25]
    assert ENV_SENSOR.temperatures is env_sensor_temperatures


@pytest.mark.parametrize("air_temp", [float("nan"), None, True])
def test_a_sensor_that_has_not_measured_has_no_temperature(air_temp: Any) -> None:
    assert env_sensor_temperatures(_feature_data(envsns={"air_temp": air_temp})) == []


def test_a_node_without_the_set_has_no_temperature() -> None:
    assert env_sensor_temperatures(_feature_data(**{NODE_SET: {"uptime": 5}})) == []
