# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture invariant: no feature set claims one CBOR key twice.

A property's integer key *is* its identity on the wire. Two properties in one
feature set sharing a key means the encoder writes both under the same map
entry and the decoder hands whichever survives to the wrong consumer — a
corruption with no exception, no log line, and no failing request.

This exists because the failure arrives through a door nothing else watches:
**git**. ``features_desc.py`` is a list of descriptors, so two branches that
each append a property claiming the same free key produce a file that merges
without a conflict, unless their additions happen to be textually adjacent.
Nothing about the merge looks wrong, and only a check like this one catches
it.

Firmware and gateway generate from this one file, so a duplicate ships to both
sides of the wire at once.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from src.mesh import features_desc


def _duplicate_keys(properties: list[Any]) -> dict[int, list[str]]:
    """Map each key claimed more than once to the names claiming it."""
    by_key: dict[int, list[str]] = defaultdict(list)
    for prop in properties:
        by_key[prop.key].append(prop.name)
    return {key: names for key, names in sorted(by_key.items()) if len(names) > 1}


class _FakeProp:
    """Minimal stand-in — the checker only reads ``key`` and ``name``."""

    def __init__(self, name: str, key: int) -> None:
        self.name = name
        self.key = key


def test_detector_catches_an_injected_duplicate() -> None:
    """The negative control.

    A green check that cannot go red is not evidence. This pins the detector
    against a schema that *is* broken, so a refactor that quietly stops
    detecting anything fails here instead of passing everywhere.
    """
    collided = _duplicate_keys(
        [
            _FakeProp("fwMainSta", 29),
            _FakeProp("commissioned", 29),
            _FakeProp("uptime", 3),
        ]
    )

    assert collided == {29: ["fwMainSta", "commissioned"]}


def test_detector_passes_a_clean_schema() -> None:
    """The other half of the control: distinct keys must not be reported."""
    assert _duplicate_keys([_FakeProp("a", 1), _FakeProp("b", 2)]) == {}


def test_no_feature_set_claims_a_cbor_key_twice() -> None:
    """The invariant itself, over the real shared schema."""
    collisions = {
        feature_set.name: dupes
        for feature_set in features_desc.FEATURE_SETS
        if (dupes := _duplicate_keys(feature_set.properties))
    }

    assert not collisions, (
        "Two properties claim the same CBOR key in one feature set. This is a "
        "wire-format corruption, not a naming problem: the decoder cannot tell "
        "them apart.\n\n"
        f"{collisions}\n\n"
        "If this appeared after a merge, that is the expected way for it to "
        "appear -- two branches each adding a property can claim one key "
        "without producing a git conflict. Resolve it by moving whichever "
        "property the firmware does not already implement, and never by "
        "reusing a retired key: an old device's stale value for the retired "
        "property would decode as the new one."
    )
