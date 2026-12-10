# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A pack's fragment claims the enable-mask bits reserved for it, and no others.

Some ``node.featureMask`` bits belong to a pack's sets. The framework keeps
those bits reserved (``RESERVED_PACK_POSITIONS``) and the pack's fragment
names the set that holds each (``Fragment.positions``), so the framework lists
none of a pack's sets and each bit keeps its meaning.
"""

from __future__ import annotations

import pytest

from src.mesh import features_core, features_demo, features_desc
from src.mesh.feature_encoder import FeatureSet, Fragment, PropAccess, PropDescriptor, PropType
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit

BIT = min(features_desc.RESERVED_PACK_POSITIONS)


def _set(name: str, key: int) -> FeatureSet:
    return FeatureSet(
        name=name,
        key=key,
        description=f"test set {name}",
        properties=[PropDescriptor("level", 1, PropType.UINT32, PropAccess.READ, description="level")],
    )


def _assemble(*packs: Fragment):
    return features_desc._assemble([features_core.CORE_FRAGMENT, features_demo.DEMO_FRAGMENT, *packs])


def test_the_framework_reserves_no_bit_it_also_holds() -> None:
    assert not features_desc.RESERVED_PACK_POSITIONS & set(features_desc.FEATURE_SET_POSITIONS.values())


def test_a_pack_takes_a_reserved_bit_by_name() -> None:
    registry = _assemble(Fragment(pack="buoy", feature_sets=[_set("buoysn", 200)], positions={"buoysn": BIT}))
    assert registry.position("buoysn") == BIT
    assert registry.position(NODE_SET) == 0


def test_a_new_pack_set_takes_none() -> None:
    registry = _assemble(Fragment(pack="buoy", feature_sets=[_set("buoysn", 200)]))
    assert not registry.has_position("buoysn")


@pytest.mark.parametrize(
    ("positions", "match"),
    [
        ({"buoysn": 13}, "a pack may claim only"),
        ({"buoysn": 0}, "a pack may claim only"),
        ({"other": BIT}, "does not define"),
    ],
)
def test_a_claim_outside_the_reservation_is_refused(positions: dict[str, int], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        _assemble(Fragment(pack="buoy", feature_sets=[_set("buoysn", 200)], positions=positions))


def test_two_packs_never_share_a_bit() -> None:
    with pytest.raises(ValueError, match=f"bit {BIT} is held by 'buoysn'"):
        _assemble(
            Fragment(pack="buoy", feature_sets=[_set("buoysn", 200)], positions={"buoysn": BIT}),
            Fragment(pack="kite", feature_sets=[_set("kitesn", 201)], positions={"kitesn": BIT}),
        )
