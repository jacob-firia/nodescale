# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The twin remembers when each property last changed on the wire.

Firmware suppresses a value that has not moved past its deadband, so a plain
poll re-sends only what changed, and on that path "last carried" and "last
changed" are the same instant. A full read is not on that path: it re-carries
every value, changed or not, and full reads are routine — first contact, every
re-registration on a mesh that partitions daily, the web's bodiless Refresh.
A stamp that moved on every full read would make a ``pwr.vBat`` frozen by a
dead coprocessor look at most a day old, and a targeted read of that very property
would erase the age it was meant to expose. So the stamp is "last changed":
a value carried unchanged keeps its earlier stamp.
"""

from __future__ import annotations

import pytest

from src.core.devices.node_domain import Node
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit

MAC = "aa:bb:cc:dd:ee:ff"


def test_every_property_a_poll_carried_for_the_first_time_takes_that_polls_stamp() -> None:
    node = Node(MAC)
    node.merge_feature_data("pwr", {"vBat": 26.1, "iBat": -0.4}, reported_at=1000.0)

    assert node.get_all_reported_at() == {"pwr": {"vBat": 1000.0, "iBat": 1000.0}}


def test_a_property_the_next_poll_did_not_carry_keeps_its_old_stamp() -> None:
    """The frozen-reading case on a differential poll: vBat stopped moving, so
    deadband keeps it off the wire while iBat keeps arriving."""
    node = Node(MAC)
    node.merge_feature_data("pwr", {"vBat": 26.1, "iBat": -0.4}, reported_at=1000.0)
    node.merge_feature_data("pwr", {"iBat": -0.5}, reported_at=1060.0)

    assert node.get_feature_data("pwr") == {"vBat": 26.1, "iBat": -0.5}
    assert node.get_all_reported_at() == {"pwr": {"vBat": 1000.0, "iBat": 1060.0}}


def test_a_full_read_that_repeats_an_unchanged_value_keeps_its_stamp() -> None:
    """The frozen-reading case through a rejoin fget or a Refresh: the device
    said the same number again, which is not news about when it last changed."""
    node = Node(MAC)
    node.merge_feature_data("pwr", {"vBat": 26.1, "iBat": -0.4}, reported_at=1000.0)
    node.merge_feature_data("pwr", {"vBat": 26.1, "iBat": -0.5}, reported_at=90_000.0)

    assert node.get_all_reported_at() == {"pwr": {"vBat": 1000.0, "iBat": 90_000.0}}


def test_a_targeted_read_of_a_frozen_value_does_not_reset_the_age_it_was_meant_to_show() -> None:
    node = Node(MAC)
    node.merge_feature_data("pwr", {"vBat": 26.1}, reported_at=1000.0)
    node.merge_feature_data("pwr", {"vBat": 26.1}, reported_at=2000.0)  # operator targets pwr.vBat

    assert node.get_all_reported_at() == {"pwr": {"vBat": 1000.0}}


def test_a_value_that_moves_and_moves_back_is_stamped_each_time() -> None:
    node = Node(MAC)
    node.merge_feature_data("envsns", {"sample_interval": 0}, reported_at=1000.0)
    node.merge_feature_data("envsns", {"sample_interval": 2}, reported_at=2000.0)
    node.merge_feature_data("envsns", {"sample_interval": 0}, reported_at=3000.0)

    assert node.get_all_reported_at() == {"envsns": {"sample_interval": 3000.0}}


def test_a_merge_that_is_not_a_device_report_leaves_no_age() -> None:
    """Boot hydration seeds ``node.featureMask`` gateway-side. A value the
    device never said has no time it said it."""
    node = Node(MAC)
    node.merge_feature_data(NODE_SET, {"featureMask": 7})

    assert node.get_feature_data(NODE_SET) == {"featureMask": 7}
    assert node.get_all_reported_at() == {}


def test_the_first_report_of_a_hydrated_value_gives_it_an_age_even_when_it_agrees() -> None:
    """The gateway guessed 7 and the device confirmed 7: unchanged in value,
    but the first time the device said it, so the first time it has an age."""
    node = Node(MAC)
    node.merge_feature_data(NODE_SET, {"featureMask": 7})
    node.merge_feature_data(NODE_SET, {"featureMask": 7}, reported_at=1000.0)

    assert node.get_all_reported_at() == {NODE_SET: {"featureMask": 1000.0}}


def test_reclassification_drops_the_stamps_with_the_values() -> None:
    node = Node(MAC)
    node.merge_feature_data("pwr", {"vBat": 26.1}, reported_at=1000.0)
    node.merge_feature_data("envsns", {"sample_interval": 0}, reported_at=1000.0)
    node.mark_for_reclassification()
    node.merge_feature_data("app", {"pct": 3}, reported_at=1500.0)

    assert node.get_all_reported_at() == {"app": {"pct": 1500.0}}


def test_pruning_a_feature_set_prunes_its_stamps() -> None:
    node = Node(MAC)
    node.merge_feature_data("pwr", {"vBat": 26.1}, reported_at=1000.0)
    node.merge_feature_data("envsns", {"sample_interval": 0}, reported_at=1000.0)
    node.set_authoritative_feature_set({"pwr"})

    assert node.get_all_reported_at() == {"pwr": {"vBat": 1000.0}}


def test_the_snapshot_is_a_copy() -> None:
    node = Node(MAC)
    node.merge_feature_data("pwr", {"vBat": 26.1}, reported_at=1000.0)
    snapshot = node.get_all_reported_at()
    snapshot["pwr"]["vBat"] = 0.0

    assert node.get_all_reported_at() == {"pwr": {"vBat": 1000.0}}
