# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A number outside its property's hinted range or choices is refused, naming them."""

from __future__ import annotations

import pytest

from src.core.devices.rules.hinted_range import hint_refusal, prop_hints
from src.core.devices.rules.validate_properties import validate_and_coerce_properties
from src.mesh import FEATURES, PropType
from src.mesh.compiled_specs import compiled_set_hints

pytestmark = pytest.mark.unit

INTERVAL = {"label": "Sample interval", "min": 1, "max": 3600}
HEATER = {"enum": {"0": "Off", "1": "On"}}


@pytest.mark.parametrize(
    ("value", "hints", "refusal"),
    [
        (30, INTERVAL, None),
        (1, INTERVAL, None),
        (3600, INTERVAL, None),
        (99999, INTERVAL, "must be between 1 and 3600"),
        (0, INTERVAL, "must be between 1 and 3600"),
        (2, HEATER, "must be one of 0 (Off), 1 (On)"),
        (1, HEATER, None),
        (5, {"min": 10}, "must be at least 10"),
        (11, {"max": 10.5}, "must be at most 10.5"),
        (7, None, None),
        (7, {"label": "No range"}, None),
    ],
)
def test_a_number_is_held_to_its_hints(value: float, hints: dict | None, refusal: str | None) -> None:
    assert hint_refusal(value, PropType.UINT16, hints) == refusal


def test_a_boolean_is_left_to_the_type_check() -> None:
    # node.commissioned carries an enum hint; its writes must not change.
    assert hint_refusal(True, PropType.BOOL, {"enum": {"0": "No", "1": "Yes"}}) is None


def test_a_float_range_is_checked() -> None:
    assert hint_refusal(20.5, PropType.FLOAT, {"min": 0, "max": 20}) == "must be between 0 and 20"


def test_prop_hints_reads_by_key() -> None:
    assert prop_hints({"props": {"4": INTERVAL}}, 4) == INTERVAL
    assert prop_hints({"props": {"4": INTERVAL}}, 5) is None
    assert prop_hints(None, 4) is None


def test_a_write_outside_a_compiled_sets_range_is_refused() -> None:
    result = validate_and_coerce_properties({"envsns": {"sample_interval": 99999}}, hints=compiled_set_hints())
    assert result.failed_properties == {"envsns": ["sample_interval: must be between 1 and 3600"]}
    assert result.valid_properties == {}


def test_without_hints_the_same_write_is_accepted() -> None:
    result = validate_and_coerce_properties({"envsns": {"sample_interval": 5000}})
    assert result.failed_properties == {}


def test_no_writable_number_of_a_set_without_a_spec_is_checked() -> None:
    # Only sets whose fragment names a spec carry hints: a pack set without one writes as before.
    hinted = compiled_set_hints()
    unhinted = [name for name in FEATURES if name not in hinted]
    assert all(prop_hints(hinted.get(name), 0) is None for name in unhinted)
