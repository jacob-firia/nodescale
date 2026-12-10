# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The mock envsensor applies the envsns settings an operator, a console or an agent writes.

The envsensor application takes a setting inside the range or enum its set's
spec file gives and keeps the old value otherwise, so the gateway sees an
out-of-range write not land. A new threshold is evaluated on the next poll.
The spec walk fails when the spec gains a writable setting the mock ignores.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from src.mesh.compiled_specs import compiled_set_hints
from src.mesh.features_desc import get_registry
from src.simulation.mock.nodes.envsensor import (
    ENVSNS_ALM_TEMP_HIGH,
    WRITABLE_SETTINGS,
    EnvSensorNode,
    setting_accepts,
)

pytestmark = pytest.mark.unit

# One in-range and one out-of-range value per setting, against the envsns spec.
CASES: dict[str, tuple[Any, Any]] = {
    "sample_interval": (30, 0),
    "heater_en": (True, 2),
    "temp_high": (40.0, 130.0),
    "temp_low": (-10.0, -41.0),
    "hum_high": (90.0, 101.0),
    "hum_low": (5.0, -1.0),
    "alarm_hyst": (1.5, 25.0),
}


def _write(node: EnvSensorNode, **props: Any) -> None:
    asyncio.run(node._process_desired_properties({"envsns": props}))


def _node() -> EnvSensorNode:
    return EnvSensorNode("env-w-1", air_temp=22.0, humidity=45.0, drift=False, tag_scanning=False)


@pytest.mark.parametrize("name", sorted(CASES))
def test_an_in_range_write_is_applied_and_reported(name: str) -> None:
    node = _node()
    good, _ = CASES[name]
    _write(node, **{name: good})
    assert node._generate_envsns_data()[name] == good


@pytest.mark.parametrize("name", sorted(CASES))
def test_an_out_of_range_write_is_refused(name: str) -> None:
    node = _node()
    before = node._generate_envsns_data()[name]
    _, bad = CASES[name]
    _write(node, **{name: bad})
    assert node._generate_envsns_data()[name] == before


def test_a_fractional_sample_interval_is_refused() -> None:
    node = _node()
    _write(node, sample_interval=12.5)
    assert node.sample_interval == 10


def test_a_new_threshold_trips_the_alarm_on_the_next_poll() -> None:
    node = _node()
    assert not node._generate_envsns_data()["alarms_active"] & (1 << ENVSNS_ALM_TEMP_HIGH)
    _write(node, temp_high=20.0)
    data = node._generate_envsns_data()
    assert data["temp_high"] == 20.0
    assert data["alarms_active"] & (1 << ENVSNS_ALM_TEMP_HIGH)


def _writable_settings_in_spec() -> list[str]:
    """Every envsns property the spec marks writable, except the alarm acknowledge register."""
    props = compiled_set_hints()["envsns"]["props"]
    by_key = {p.key: p.name for p in get_registry().features["envsns"].properties}
    return sorted(by_key[int(k)] for k, h in props.items() if h.get("writable") and h.get("kind") != "alarm_ack")


@pytest.mark.parametrize("name", _writable_settings_in_spec())
def test_the_mock_applies_every_writable_setting_the_spec_names(name: str) -> None:
    assert name in WRITABLE_SETTINGS, f"envsns.{name} is writable in the spec, and the mock ignores writes to it"
    hints = compiled_set_hints()["envsns"]["props"][
        str(next(p.key for p in get_registry().features["envsns"].properties if p.name == name))
    ]
    if "enum" in hints:
        value: Any = WRITABLE_SETTINGS[name](int(max(hints["enum"], key=int)))
    else:
        value = WRITABLE_SETTINGS[name]((hints["min"] + hints["max"]) / 2)
    assert setting_accepts(name, value)
    node = _node()
    _write(node, **{name: value})
    assert getattr(node, name) == value


def test_the_spec_names_every_setting_the_mock_applies() -> None:
    assert sorted(WRITABLE_SETTINGS) == _writable_settings_in_spec()
