# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``resolve_access`` answers from the schema once per property, then from memory.

Device summaries judge every property of every device they rebuild, and each
judgment asks for the property's access, so the lookup sits in a per-device,
per-property loop. The answer is a fixed fact of the compiled-in schema, which
never changes while the process runs.
"""

from __future__ import annotations

import pytest

from src.core.devices.rules.property_judgment import resolve_access
from src.mesh.feature_encoder import PropAccess
from src.mesh.features_desc import get_registry

pytestmark = pytest.mark.unit


def _from_the_schema(feature_set: str, prop_name: str) -> tuple[bool, bool, bool]:
    fs = get_registry().features.get(feature_set)
    prop = fs.get_prop_by_name(prop_name) if fs is not None else None
    if prop is None:
        return (False, False, False)
    return (
        bool(prop.access & PropAccess.WRITE),
        bool(prop.access & PropAccess.NV),
        bool(prop.access & PropAccess.VOLATILE),
    )


def test_every_property_answers_as_the_schema_does() -> None:
    every = [(fs.name, prop.name) for fs in get_registry().features.values() for prop in fs.properties]
    assert every
    for feature_set, prop_name in [*every, ("envsns", "noSuchProperty"), ("noSuchFeature", "uptime")]:
        assert resolve_access(feature_set, prop_name) == _from_the_schema(feature_set, prop_name)


def test_a_repeated_lookup_is_answered_from_memory() -> None:
    resolve_access("envsns", "sample_interval")
    before = resolve_access.cache_info().hits

    resolve_access("envsns", "sample_interval")

    assert resolve_access.cache_info().hits == before + 1
