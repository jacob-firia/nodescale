# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Signal strength belongs to the node, not to the poll.

``node.meshRssi`` is not drawn fresh across the whole band on every poll. Two
surfaces classify on it — the weak-links overlay and the per-node reliability
rows — and a per-poll draw would show a different fleet every few seconds,
because the value would describe the moment it was read rather than the radio
path it is supposed to measure. A third of every fleet would also land in
"poor", making the overlay permanently crowded and therefore useless as a signal.

A real link does drift, by a couple of dB. So the model is a baseline drawn once
per node with bounded jitter on top, and the bound is chosen so the drift can
never carry a node across a ``classify_rssi`` boundary.
"""

from __future__ import annotations

from unittest.mock import Mock, patch

import pytest

from src.core.devices.rules.topology_rules import classify_rssi
from src.simulation.mock.core.base_node import _MESH_RSSI_BANDS, _MESH_RSSI_JITTER_DB, MockNode

pytestmark = pytest.mark.unit


def _make_node(device_id: str = "tst_node-1") -> MockNode:
    mock_rpc = Mock()
    mock_rpc.register_handler = Mock()
    mock_udp = Mock()
    mock_udp.register_handler = Mock()
    with patch.object(MockNode, "_load_default_alarm_configs"):
        return MockNode(device_id, mock_rpc, mock_udp)


class TestTheBandsAreSafeFromTheJitter:
    """Pure arithmetic on the table — no node needed, and it is the whole point."""

    @pytest.mark.parametrize("band", _MESH_RSSI_BANDS, ids=lambda b: f"{b[1]}..{b[2]}dBm")
    def test_a_band_classifies_the_same_way_at_both_jittered_extremes(self, band: tuple[int, int, int]) -> None:
        _weight, low, high = band
        weakest = classify_rssi(low - _MESH_RSSI_JITTER_DB)
        strongest = classify_rssi(high + _MESH_RSSI_JITTER_DB)
        assert weakest == strongest, (
            f"band {low}..{high} dBm straddles a classify_rssi boundary once "
            f"±{_MESH_RSSI_JITTER_DB} dB of jitter is applied: "
            f"{low - _MESH_RSSI_JITTER_DB} is {weakest}, {high + _MESH_RSSI_JITTER_DB} is {strongest}"
        )

    def test_every_quality_the_gateway_can_report_has_a_band(self) -> None:
        """A fleet that is all one quality exercises neither overlay nor filter."""
        qualities = {classify_rssi(low) for _weight, low, _high in _MESH_RSSI_BANDS}
        assert qualities == {"good", "medium", "poor"}

    def test_most_of_a_field_is_healthy(self) -> None:
        """Weighted so weak links are the exception, as on a commissioned site."""
        weights = {classify_rssi(low): weight for weight, low, _high in _MESH_RSSI_BANDS}
        assert weights["good"] > weights["medium"] + weights["poor"]


class TestOneNode:
    def test_the_reported_value_moves_but_never_changes_quality(self) -> None:
        node = _make_node()
        readings = [node._mesh_rssi_jittered() for _ in range(200)]

        assert (
            len({classify_rssi(r) for r in readings}) == 1
        ), f"one node reported more than one link quality: {sorted(set(readings))}"
        assert max(readings) - min(readings) <= 2 * _MESH_RSSI_JITTER_DB

    def test_the_baseline_is_drawn_once(self) -> None:
        """Not per poll: a node's radio path is a fact about where it was installed."""
        node = _make_node()
        before = node._mesh_rssi_baseline
        for _ in range(50):
            node._generate_node_data()
        assert node._mesh_rssi_baseline == before

    def test_the_polled_property_uses_the_baseline(self) -> None:
        node = _make_node()
        reported = [node._generate_node_data()["meshRssi"] for _ in range(50)]
        assert all(abs(r - node._mesh_rssi_baseline) <= _MESH_RSSI_JITTER_DB for r in reported)


class TestAFleet:
    def test_nodes_do_not_all_share_one_radio_path(self) -> None:
        nodes = [_make_node(f"wp_{i:03d}") for i in range(60)]
        baselines = {n._mesh_rssi_baseline for n in nodes}
        assert len(baselines) > 5, f"a fleet of near-identical links: {sorted(baselines)}"

    def test_a_fleet_contains_both_healthy_and_weak_links(self) -> None:
        """With the default simulation seed. If this ever fails on a seed change,
        the fleet has stopped containing the states the overlays exist to show —
        widen the fleet or the weights, don't loosen the assertion."""
        nodes = [_make_node(f"wp_{i:03d}") for i in range(60)]
        qualities = {classify_rssi(n._mesh_rssi_baseline) for n in nodes}
        assert "good" in qualities
        assert qualities - {"good"}, "no marginal links anywhere in a 60-node fleet"
