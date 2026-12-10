# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture invariant: the commissioned flag is one agreed descriptor.

The gateway declares the device-side commissioned property in exactly one place
— ``src/core/devices/constants/commissioned_property.py`` — and every writer
names it through those constants. This test asserts the shared schema
(``shared/features_desc.py``, the file firmware generates ``features.{c,h}``
from) still agrees with that declaration, field by field.

Why this exists: if the two disagree, the failure is silent — the gateway
writes ``node.commissioned``, firmware without that key drops it, and the write
reports success. This test turns that silence into a loud, named failure.

When it goes red, read the assertion message, change the constants module to
match what the firmware has, and every gateway writer follows automatically.
"""

from __future__ import annotations

import pytest

from src.core.devices.constants.commissioned_property import (
    COMMISSIONED_ACCESS,
    COMMISSIONED_CBOR_KEY,
    COMMISSIONED_DEFAULT,
    COMMISSIONED_FEATURE_SET,
    COMMISSIONED_PROPERTY,
    COMMISSIONED_TYPE,
)
from src.core.devices.use_cases.commands.commands_domain import get_nv_property_names
from src.mesh import features_desc


def _descriptor():
    """The shared schema's descriptor for the declared property, or None."""
    for feature_set in features_desc.FEATURE_SETS:
        if feature_set.name != COMMISSIONED_FEATURE_SET:
            continue
        for prop in feature_set.properties:
            if prop.name == COMMISSIONED_PROPERTY:
                return prop
    return None


@pytest.mark.unit
def test_the_declared_property_exists_in_the_shared_schema():
    assert _descriptor() is not None, (
        f"The gateway declares {COMMISSIONED_FEATURE_SET}.{COMMISSIONED_PROPERTY} "
        f"in src/core/devices/constants/commissioned_property.py, but no such "
        f"property exists in shared/features_desc.py.\n\n"
        f"If firmware renamed or moved the flag, update the constants module to "
        f"match — that is the one file the whole gateway side reads."
    )


@pytest.mark.unit
def test_the_descriptor_matches_the_gateway_declaration():
    prop = _descriptor()
    assert prop is not None  # covered by the test above

    actual = {
        "cbor_key": prop.key,
        "type": prop.prop_type,
        "access": prop.access,
        "default": prop.init_value,
    }
    expected = {
        "cbor_key": COMMISSIONED_CBOR_KEY,
        "type": COMMISSIONED_TYPE,
        "access": COMMISSIONED_ACCESS,
        "default": COMMISSIONED_DEFAULT,
    }
    mismatches = {field: (expected[field], actual[field]) for field in expected if expected[field] != actual[field]}
    assert not mismatches, (
        f"{COMMISSIONED_FEATURE_SET}.{COMMISSIONED_PROPERTY} in the shared schema "
        f"no longer matches the gateway's declaration.\n\n"
        + "\n".join(
            f"  {field}: gateway expects {exp!r}, schema has {act!r}" for field, (exp, act) in mismatches.items()
        )
        + "\n\nReconcile src/core/devices/constants/commissioned_property.py with "
        "shared/features_desc.py. Access in particular is load-bearing: a plain "
        "RW flag is not persisted by firmware and not replayed by the gateway, so "
        "an operator's commissioning would silently disappear on a power cycle."
    )


@pytest.mark.unit
def test_the_flag_is_carried_as_a_persistent_gateway_goal():
    """RW_NV membership is what makes the gateway store and replay the flag.

    ``get_nv_property_names()`` is the set Twin Wins re-enforces and the NV
    replay path writes to a replacement device. A commissioned flag outside it
    would be written once and forgotten.
    """
    nv_props = get_nv_property_names()
    assert COMMISSIONED_PROPERTY in nv_props.get(COMMISSIONED_FEATURE_SET, set()), (
        f"{COMMISSIONED_FEATURE_SET}.{COMMISSIONED_PROPERTY} is not in the "
        f"gateway's RW_NV property set, so it would never be persisted as a "
        f"desired goal, re-enforced by Twin Wins, or replayed to a replaced "
        f"device."
    )


@pytest.mark.unit
def test_the_declared_key_is_not_shared_with_another_property():
    """A key collision would make two properties indistinguishable on the wire."""
    feature_set = next(fs for fs in features_desc.FEATURE_SETS if fs.name == COMMISSIONED_FEATURE_SET)
    claimants = [prop.name for prop in feature_set.properties if prop.key == COMMISSIONED_CBOR_KEY]
    assert claimants == [COMMISSIONED_PROPERTY], (
        f"CBOR key {COMMISSIONED_CBOR_KEY} in the {COMMISSIONED_FEATURE_SET} set is "
        f"claimed by {claimants}, not solely by {COMMISSIONED_PROPERTY!r}. Two "
        f"properties sharing a key cannot be told apart on the wire."
    )
