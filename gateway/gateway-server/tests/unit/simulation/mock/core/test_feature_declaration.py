# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A mock node declares every set it reports, including one with no mask position.

A pack set added after the enable mask was frozen has a key but no position.
The node must still declare it, through the key array: a positional mask that
left it out would tell the gateway the node does not run it, and the gateway
would prune the set's data and never classify the node by it.
"""

import pytest

from src.core.devices.feature_dialects import decode_enabled_sets
from src.mesh.features_desc import NODE_SET, get_registry
from src.simulation.mock.core.base_node import MockNode


def _feature_data(*sets: str) -> dict[str, dict[str, object]]:
    data: dict[str, dict[str, object]] = {name: {} for name in sets}
    data[NODE_SET] = {"featureMask": 0}
    return data


def _declare(*sets: str) -> dict[str, object]:
    node = MockNode("tst_node-1")
    return node._stamp_feature_mask(_feature_data(NODE_SET, "pwr", *sets))[NODE_SET]


def test_a_set_without_a_mask_position_is_declared_by_key(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = get_registry()
    monkeypatch.delitem(registry.positions, "envsns")

    node_props = _declare("envsns")

    assert node_props["featureMask"] == registry.always_on_mask()  # no bit for a set with no position
    assert registry.get_feature_key("envsns") in node_props["featSets"]
    assert "envsns" in decode_enabled_sets(node_props, set(), None)


def test_every_node_declares_by_key() -> None:
    """As the framework's node core does: featSets, and the mask at the live positions beside it."""
    registry = get_registry()
    node_props = _declare("tagctl")

    feat_sets = node_props["featSets"]
    assert isinstance(feat_sets, list)
    assert set(feat_sets) == {registry.get_feature_key(n) for n in (NODE_SET, "pwr", "tagctl")}
    assert node_props["featureMask"] == registry.always_on_mask() | registry.feature_bit("tagctl")
    assert decode_enabled_sets(node_props, set(), None) == {NODE_SET, "pwr", "tagctl"}
