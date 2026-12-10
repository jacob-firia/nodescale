# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A property a pack registers as a direction takes +1 or -1 and nothing else."""

from __future__ import annotations

import pytest

from src.core.devices.rules import unit_sign
from src.core.devices.rules.validate_properties import validate_and_coerce_properties
from src.mesh.feature_encoder import FeatureSet, PropAccess, PropDescriptor, PropType

pytestmark = pytest.mark.unit

# A set no framework node carries, passed as a learned set so the test needs no fragment.
_PROBE = FeatureSet(
    "probe",
    4,
    [
        PropDescriptor("turnSign", 0, PropType.FLOAT, PropAccess.RW, description="direction"),
        PropDescriptor("gain", 1, PropType.FLOAT, PropAccess.RW, description="gain"),
    ],
)


@pytest.fixture
def registered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(unit_sign, "_unit_sign_properties", set())
    unit_sign.register_unit_sign_property("probe", "turnSign")
    unit_sign.register_unit_sign_property("probe", "turnSign")


def _validate(props: dict[str, float]):
    return validate_and_coerce_properties({"probe": props}, features_registry={}, learned={"probe": _PROBE})


@pytest.mark.parametrize("value", [1.0, -1.0, 1, -1])
def test_a_registered_property_takes_a_unit_sign(registered: None, value: float) -> None:
    result = _validate({"turnSign": value})
    assert result.failed_properties == {}
    assert result.valid_properties == {"probe": {"turnSign": float(value)}}


@pytest.mark.parametrize("value", [0.0, -0.0, 0, 0.5, -0.99, 2.0, 1.5])
def test_a_registered_property_refuses_anything_else_by_name(registered: None, value: float) -> None:
    result = _validate({"turnSign": value, "gain": 0.5})
    assert result.failed_properties == {"probe": ["turnSign: must be +1 or -1"]}
    assert result.valid_properties == {"probe": {"gain": 0.5}}


def test_an_unregistered_property_takes_any_number(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(unit_sign, "_unit_sign_properties", set())
    result = _validate({"turnSign": 0.0})
    assert result.failed_properties == {}
    assert result.valid_properties == {"probe": {"turnSign": 0.0}}
