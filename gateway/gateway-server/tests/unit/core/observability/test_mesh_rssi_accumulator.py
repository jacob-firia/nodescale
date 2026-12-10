# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""RSSI sampling between mesh-rollup flushes.

This exists because a once-per-bucket reading cannot describe a spread: sampled
at flush time only, "average" and "worst" would be the same number wearing two
names and `rssi_samples` would always be 1 — three columns that look like a
distribution and are one reading.

The two things worth pinning are that a never-reported node contributes nothing
rather than a floor value (the -255 sentinel averaged in would drag a healthy
window down to a number nobody measured), and that draining closes the window,
so a quiet ten minutes cannot inherit the previous ten minutes' readings.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from src.core.observability.use_cases.mesh_rssi_accumulator import MeshRssiAccumulator
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


def _gateway(*macs: str) -> SimpleNamespace:
    return SimpleNamespace(registered_nodes={m: SimpleNamespace(mac=m) for m in macs})


class _Registry:
    def __init__(self, rssi: dict[str, int | None], nodes: dict[str, str] | None = None) -> None:
        self._rssi = rssi
        self._nodes = nodes or {}

    def node_for_mac(self, mac: str) -> str | None:
        return self._nodes.get(mac)

    def get(self, mac: str) -> Any:
        if mac not in self._rssi:
            return None
        value = self._rssi[mac]
        data = {} if value is None else {NODE_SET: {"meshRssi": value}}
        return SimpleNamespace(get_feature_data=lambda name: data.get(name))


class TestSampling:
    def test_it_records_one_reading_per_node(self) -> None:
        acc = MeshRssiAccumulator()

        assert acc.sample(_gateway("aa", "bb"), _Registry({"aa": -70, "bb": -80})) == 2

    def test_readings_accumulate_across_ticks(self) -> None:
        """Ten ticks a bucket is what makes avg and worst mean different things."""
        acc = MeshRssiAccumulator()
        registry = _Registry({"aa": -70})
        for _ in range(3):
            acc.sample(_gateway("aa"), registry)

        assert acc.drain()["aa"][2] == 3

    def test_a_node_that_never_reported_contributes_nothing(self) -> None:
        """-255 is the firmware's "no reading" sentinel. Averaging it in would
        drag a healthy window to a number nobody measured."""
        acc = MeshRssiAccumulator()

        assert acc.sample(_gateway("aa"), _Registry({"aa": -255})) == 0
        assert acc.drain() == {}

    def test_a_node_without_the_node_set_contributes_nothing(self) -> None:
        acc = MeshRssiAccumulator()

        assert acc.sample(_gateway("aa"), _Registry({"aa": None})) == 0

    def test_a_node_the_registry_does_not_know_is_skipped(self) -> None:
        acc = MeshRssiAccumulator()

        assert acc.sample(_gateway("aa"), _Registry({})) == 0

    def test_it_keys_on_the_node_id_when_there_is_one(self) -> None:
        """Must match the rollup rows, which the charts read by node."""
        acc = MeshRssiAccumulator()
        acc.sample(_gateway("aa"), _Registry({"aa": -70}, {"aa": "node-aa"}))

        assert list(acc.drain()) == ["node-aa"]

    def test_no_gateway_yet_samples_nothing(self) -> None:
        assert MeshRssiAccumulator().sample(None, _Registry({})) == 0

    def test_no_registry_samples_nothing(self) -> None:
        assert MeshRssiAccumulator().sample(_gateway("aa"), None) == 0


class TestDraining:
    def test_it_reports_average_worst_and_count(self) -> None:
        acc = MeshRssiAccumulator()
        registry_strong = _Registry({"aa": -60})
        registry_weak = _Registry({"aa": -95})
        acc.sample(_gateway("aa"), registry_strong)
        acc.sample(_gateway("aa"), registry_weak)

        avg, worst, samples = acc.drain()["aa"]
        assert samples == 2
        assert worst < avg  # the bad minute survives the average

    def test_draining_closes_the_window(self) -> None:
        """A sample belongs to exactly one bucket. Carrying it forward would let
        a window with no readings inherit the last one's and look like data."""
        acc = MeshRssiAccumulator()
        acc.sample(_gateway("aa"), _Registry({"aa": -70}))
        acc.drain()

        assert acc.drain() == {}

    def test_an_untouched_accumulator_drains_empty(self) -> None:
        assert MeshRssiAccumulator().drain() == {}

    def test_a_single_sample_reports_a_count_of_one(self) -> None:
        """So a reader can see that "avg" and "worst" describe one reading and
        discount the spread accordingly."""
        acc = MeshRssiAccumulator()
        acc.sample(_gateway("aa"), _Registry({"aa": -70}))

        avg, worst, samples = acc.drain()["aa"]
        assert samples == 1
        assert avg == worst
