# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Characterization tests for FeatureSet + FeatureAccumulator (domain layer).

The accumulator lives in src.core.devices.feature_accumulator
(FeatureAccumulator), not in the transport layer, and this file tests it
directly. test_feature_accumulator_extracted.py covers the same ground.
"""

from __future__ import annotations

import pytest

from src.core.devices.feature_accumulator import FeatureAccumulator
from src.core.devices.feature_set import FeatureSet
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


@pytest.fixture
def acc() -> FeatureAccumulator:
    return FeatureAccumulator(mac="aa:bb:cc:dd:ee:02", uri="coap://[fd00::2]")


# ---------------------------------------------------------------------------
# FeatureSet
# ---------------------------------------------------------------------------


def test_feature_set_init_with_data() -> None:
    fs = FeatureSet("envsns", {"mode": "AUTO"})
    assert fs.name == "envsns"
    assert fs.data == {"mode": "AUTO"}


def test_feature_set_init_without_data() -> None:
    fs = FeatureSet(NODE_SET)
    assert fs.data == {}


def test_feature_set_update_merges() -> None:
    fs = FeatureSet("envsns", {"mode": "AUTO", "temp_high": 0.0})
    fs.update({"temp_high": 45.0})
    assert fs.data == {"mode": "AUTO", "temp_high": 45.0}


def test_feature_set_get_data_returns_copy() -> None:
    fs = FeatureSet(NODE_SET, {"uptime": 100})
    snapshot = fs.get_data()
    snapshot["uptime"] = 999
    assert fs.data["uptime"] == 100


def test_feature_set_str() -> None:
    fs = FeatureSet(NODE_SET, {"uptime": 50})
    assert str(fs) == "node: {'uptime': 50}"


# ---------------------------------------------------------------------------
# Accumulator (domain layer — FeatureAccumulator)
# ---------------------------------------------------------------------------


def test_get_feature_set_missing_returns_none(acc: FeatureAccumulator) -> None:
    assert acc.get_feature_set("never_seen") is None


def test_get_reported_data_returns_full_snapshot(acc: FeatureAccumulator) -> None:
    """The snapshot includes every feature set that has been touched."""
    acc.feature_sets[NODE_SET] = FeatureSet(NODE_SET, {"uptime": 10})
    acc.feature_sets["envsns"] = FeatureSet("envsns", {"air_temp": 25.0})
    snapshot = acc.get_reported_data()
    assert set(snapshot.keys()) == {NODE_SET, "envsns"}
    assert snapshot[NODE_SET]["uptime"] == 10
    assert snapshot["envsns"]["air_temp"] == 25.0


def test_get_reported_data_returns_independent_dicts(acc: FeatureAccumulator) -> None:
    acc.feature_sets[NODE_SET] = FeatureSet(NODE_SET, {"uptime": 10})
    snapshot = acc.get_reported_data()
    snapshot[NODE_SET]["uptime"] = 999
    node_props = acc.get_feature_set(NODE_SET)
    assert node_props is not None
    assert node_props.data["uptime"] == 10
