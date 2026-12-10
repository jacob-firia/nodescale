# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the weighted-centroid position estimator."""

from __future__ import annotations

import math

import pytest

from src.core.asset_tags.use_cases.asset_tag import NodeObservation
from src.core.asset_tags.use_cases.services.position_estimator import estimate_position
from src.core.devices.geo_position import GeoPosition

pytestmark = pytest.mark.unit


def _obs(rssi: float) -> NodeObservation:
    from datetime import UTC, datetime

    return NodeObservation(
        last_rssi_dbm=rssi,
        last_seen_at=datetime.fromtimestamp(1_700_000_000.0, tz=UTC),
        sighting_count=1,
    )


class TestEstimatePosition:
    def test_returns_none_when_zero_anchors_meet_threshold(self) -> None:
        result = estimate_position(
            observations={"wp1": _obs(-80.0)},
            node_positions={"wp1": GeoPosition(lat=10.0, lng=20.0)},
            threshold_dbm=-60.0,
        )
        assert result is None

    def test_returns_single_anchor_position_when_one_anchor_meets_threshold(self) -> None:
        result = estimate_position(
            observations={"wp1": _obs(-50.0)},
            node_positions={"wp1": GeoPosition(lat=10.0, lng=20.0)},
            threshold_dbm=-60.0,
        )
        assert result is not None
        assert result.lat == 10.0
        assert result.lng == 20.0
        assert result.uncertainty_m == 0.0
        assert result.n_anchors == 1
        assert result.method == "single_anchor_proximity"

    def test_single_anchor_below_threshold_returns_none(self) -> None:
        """The single-anchor branch still respects the RSSI floor."""
        result = estimate_position(
            observations={"wp1": _obs(-95.0)},  # below -60 threshold
            node_positions={"wp1": GeoPosition(lat=10.0, lng=20.0)},
            threshold_dbm=-60.0,
        )
        assert result is None

    def test_single_anchor_with_unknown_position_returns_none(self) -> None:
        """A qualifying observation whose node has no position cannot anchor a tag."""
        result = estimate_position(
            observations={"wp_no_pos": _obs(-50.0)},
            node_positions={},  # node omitted → uncommissioned
            threshold_dbm=-60.0,
        )
        assert result is None

    def test_zero_qualifying_anchors_returns_none(self) -> None:
        """No observations at all → None (regression check)."""
        result = estimate_position(
            observations={},
            node_positions={"wp1": GeoPosition(lat=10.0, lng=20.0)},
            threshold_dbm=-60.0,
        )
        assert result is None

    def test_two_equidistant_anchors_centroid_is_midpoint(self) -> None:
        result = estimate_position(
            observations={
                "wp1": _obs(-50.0),
                "wp2": _obs(-50.0),
            },
            node_positions={
                "wp1": GeoPosition(lat=0.0, lng=0.0),
                "wp2": GeoPosition(lat=10.0, lng=0.0),
            },
            threshold_dbm=-60.0,
        )
        assert result is not None
        assert result.lat == pytest.approx(5.0)
        assert result.lng == pytest.approx(0.0)
        assert result.n_anchors == 2
        assert result.uncertainty_m > 0.0

    def test_three_anchors_pulled_toward_strongest(self) -> None:
        result = estimate_position(
            observations={
                "wp_close": _obs(-40.0),
                "wp_far_a": _obs(-70.0),
                "wp_far_b": _obs(-70.0),
            },
            node_positions={
                "wp_close": GeoPosition(lat=0.0, lng=0.0),
                "wp_far_a": GeoPosition(lat=10.0, lng=0.0),
                "wp_far_b": GeoPosition(lat=0.0, lng=10.0),
            },
            threshold_dbm=-80.0,
        )
        assert result is not None
        # Linearized weights: 10**(-40/20)=0.01 vs 10**(-70/20)=3.16e-4
        # Strong anchor dominates; centroid sits very close to (0, 0).
        assert result.lat < 1.0
        assert result.lng < 1.0
        assert result.n_anchors == 3

    def test_uncommissioned_node_excluded(self) -> None:
        result = estimate_position(
            observations={
                "wp_with_pos": _obs(-50.0),
                "wp_no_pos": _obs(-50.0),
            },
            node_positions={
                "wp_with_pos": GeoPosition(lat=5.0, lng=5.0),
                # wp_no_pos intentionally omitted
            },
            threshold_dbm=-60.0,
        )
        # Uncommissioned node is excluded; one qualifying anchor → single_anchor_proximity.
        assert result is not None
        assert result.lat == 5.0
        assert result.lng == 5.0
        assert result.n_anchors == 1
        assert result.method == "single_anchor_proximity"

    def test_below_threshold_observation_dropped_before_count(self) -> None:
        result = estimate_position(
            observations={
                "wp1": _obs(-50.0),
                "wp2": _obs(-50.0),
                "wp3": _obs(-90.0),  # below threshold; ignored
            },
            node_positions={
                "wp1": GeoPosition(lat=0.0, lng=0.0),
                "wp2": GeoPosition(lat=10.0, lng=0.0),
                "wp3": GeoPosition(lat=5.0, lng=100.0),
            },
            threshold_dbm=-60.0,
        )
        assert result is not None
        assert result.n_anchors == 2

    def test_method_literal_is_weighted_centroid(self) -> None:
        result = estimate_position(
            observations={
                "wp1": _obs(-50.0),
                "wp2": _obs(-50.0),
            },
            node_positions={
                "wp1": GeoPosition(lat=0.0, lng=0.0),
                "wp2": GeoPosition(lat=10.0, lng=10.0),
            },
            threshold_dbm=-60.0,
        )
        assert result is not None
        assert result.method == "weighted_centroid"

    def test_uncertainty_is_finite_and_nonnegative(self) -> None:
        result = estimate_position(
            observations={
                "wp1": _obs(-50.0),
                "wp2": _obs(-50.0),
                "wp3": _obs(-50.0),
            },
            node_positions={
                "wp1": GeoPosition(lat=0.0, lng=0.0),
                "wp2": GeoPosition(lat=10.0, lng=0.0),
                "wp3": GeoPosition(lat=5.0, lng=10.0),
            },
            threshold_dbm=-60.0,
        )
        assert result is not None
        assert math.isfinite(result.uncertainty_m)
        assert result.uncertainty_m >= 0.0
