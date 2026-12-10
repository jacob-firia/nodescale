# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Position estimator for asset tags.

Given a tag's per-node observations and the geographic positions of
commissioned nodes, estimate (lat, lng) plus a single-scalar
uncertainty in meters. Returns None when no anchor meets the threshold
or has a known position. With one qualifying anchor, returns the
anchor's own coordinates flagged ``method="single_anchor_proximity"``
(uncertainty_m=0.0). With two or more, returns the weighted centroid.

The centroid is weighted:

    weight_i = 10 ** (rssi_i / 20)        # linearizes dBm
    lat = sum(w_i * lat_i) / sum(w_i)
    lng = sum(w_i * lng_i) / sum(w_i)

Uncertainty for the centroid is the weighted standard deviation of
anchor positions about the centroid, expressed in meters via a 111_320
m/deg conversion at the equator. This is intentionally rough: it
is an honest "how spread out are the contributing anchors" number
rather than a calibrated multilateration error.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from src.core.asset_tags.use_cases.asset_tag import NodeObservation
    from src.core.devices.geo_position import GeoPosition

# Approximate meters per degree at the equator. Both lat and lng use the
# same constant — a 5-15 m fudge near the poles is acceptable for
# a "fuzziness" number.
METERS_PER_DEGREE = 111_320.0


@dataclass(frozen=True, slots=True)
class EstimatedPosition:
    """Result of weighted-centroid estimation."""

    lat: float
    lng: float
    uncertainty_m: float
    n_anchors: int
    method: Literal["weighted_centroid", "single_anchor_proximity"]


def estimate_position(
    *,
    observations: dict[str, NodeObservation],
    node_positions: dict[str, GeoPosition],
    threshold_dbm: float,
) -> EstimatedPosition | None:
    """Compute weighted-centroid position from observations + anchor positions.

    Args:
        observations: One tag's per-node observations (key: device_id).
        node_positions: Commissioned node positions (key: device_id).
            Nodes without a known position must be omitted.
        threshold_dbm: Minimum RSSI for an observation to contribute.

    Returns:
        EstimatedPosition. With one qualifying anchor, the result is the
        anchor's own coordinates flagged ``single_anchor_proximity``.
        With two or more, the weighted centroid (``weighted_centroid``).
        Returns None when no anchor qualifies.
    """
    qualifying: list[tuple[float, GeoPosition]] = []
    for device_id, obs in observations.items():
        if obs.last_rssi_dbm < threshold_dbm:
            continue
        position = node_positions.get(device_id)
        if position is None:
            continue
        qualifying.append((obs.last_rssi_dbm, position))

    if len(qualifying) == 0:
        return None
    if len(qualifying) == 1:
        _, anchor = qualifying[0]
        return EstimatedPosition(
            lat=anchor.lat,
            lng=anchor.lng,
            uncertainty_m=0.0,
            n_anchors=1,
            method="single_anchor_proximity",
        )

    total_weight = 0.0
    weighted_lat = 0.0
    weighted_lng = 0.0
    for rssi, pos in qualifying:
        w = 10.0 ** (rssi / 20.0)
        total_weight += w
        weighted_lat += w * pos.lat
        weighted_lng += w * pos.lng

    if total_weight <= 0.0:
        return None

    lat = weighted_lat / total_weight
    lng = weighted_lng / total_weight

    # Weighted variance of anchor positions about the centroid.
    var_lat = 0.0
    var_lng = 0.0
    for rssi, pos in qualifying:
        w = 10.0 ** (rssi / 20.0)
        var_lat += w * (pos.lat - lat) ** 2
        var_lng += w * (pos.lng - lng) ** 2
    var_lat /= total_weight
    var_lng /= total_weight

    spread_deg = math.sqrt(var_lat + var_lng)
    uncertainty_m = spread_deg * METERS_PER_DEGREE

    return EstimatedPosition(
        lat=lat,
        lng=lng,
        uncertainty_m=uncertainty_m,
        n_anchors=len(qualifying),
        method="weighted_centroid",
    )
