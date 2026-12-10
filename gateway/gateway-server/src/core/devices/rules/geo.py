# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Geographic positioning utilities for node placement.

Pure functions for computing node positions and generating
sequential names. No external dependencies (stdlib only).
"""

import math
import re
from collections.abc import Iterable

from src.mesh.features_desc import NODE_SET

#: The default names the gateway gives a node it commissions, ``N-{integer}``.
#: Names a person chose (e.g. "ENV-Lab1", "SENSOR-1", "bad_node") do not match,
#: so the allocator competes only with other default names. Auto-commissioning
#: and the commissioning checklist read the same constant.
DEFAULT_NAME_PATTERN = re.compile(r"^N-(\d+)$")


def calculate_pyramid_position(gateway_lat: float, gateway_lng: float, pyramid_index: int) -> tuple[float, float]:
    """Calculate lat/lng position for a node in pyramid formation.

    First node is 100m north of gateway (tip of pyramid).
    Subsequent nodes form expanding rows northward.

    Args:
        gateway_lat: Gateway latitude
        gateway_lng: Gateway longitude
        pyramid_index: Zero-based index of the node (0 = first node)

    Returns:
        Tuple of (latitude, longitude) for the node position
    """
    METERS_PER_DEGREE_LAT = 111111  # noqa: N806
    FIRST_NODE_DISTANCE_NORTH = 100  # noqa: N806
    TIER_SPACING_NORTH = 80  # noqa: N806
    NODE_SPACING_HORIZONTAL = 60  # noqa: N806

    meters_per_degree_lng = METERS_PER_DEGREE_LAT * math.cos(math.radians(gateway_lat))

    if pyramid_index == 0:
        lat_offset = FIRST_NODE_DISTANCE_NORTH / METERS_PER_DEGREE_LAT
        return (gateway_lat + lat_offset, gateway_lng)

    row = 0
    nodes_before_row = 0

    while nodes_before_row + row + 1 <= pyramid_index:
        nodes_before_row += row + 1
        row += 1

    position_in_row = pyramid_index - nodes_before_row
    nodes_in_row = row + 1

    vertical_distance = FIRST_NODE_DISTANCE_NORTH + (row * TIER_SPACING_NORTH)
    lat_offset = vertical_distance / METERS_PER_DEGREE_LAT

    total_row_width = (nodes_in_row - 1) * NODE_SPACING_HORIZONTAL
    leftmost_offset = -total_row_width / 2
    horizontal_distance = leftmost_offset + (position_in_row * NODE_SPACING_HORIZONTAL)
    lng_offset = horizontal_distance / meters_per_degree_lng

    return (gateway_lat + lat_offset, gateway_lng + lng_offset)


def get_next_node_name(existing_names: Iterable[str | None]) -> str:
    """Allocate the next sequential auto-commission node name.

    Algorithm: scan ``existing_names`` for entries matching the literal pattern
    ``N-{integer}``, take ``max(N)``, and return ``f"N-{max + 1}"``. Names that
    don't match the pattern (e.g. user renames like 'ENV-Lab1',
    'bad_node') are ignored — the allocator only competes with other
    auto-allocated ``N-{integer}`` names.

    It takes the highest number rather than counting the auto-commissioned
    rows: a count falls whenever such a row leaves the store (a dev-mocknet
    reset, an operator decommission), and the next count would hand out a
    name already in use. ``max(N) + 1`` survives any row removal short of
    deleting the highest-numbered row, and the caller's uniqueness
    sanity-check (auto_commission.py) covers that remaining edge.

    Args:
        existing_names: All node names currently in the store. ``None`` /
            empty entries are skipped. Iterable is consumed once.

    Returns:
        Next node name like ``"N-1"``, ``"N-2"``, etc. Always strictly
        greater than every ``N-{integer}`` name in ``existing_names``.
    """
    max_n = 0
    for name in existing_names:
        if not name:
            continue
        match = DEFAULT_NAME_PATTERN.match(name)
        if match:
            n = int(match.group(1))
            if n > max_n:
                max_n = n
    return f"N-{max_n + 1}"


def _decimicrodegrees_to_degrees(value: int) -> float:
    """Convert a decimicrodegree integer (degrees * 1e7) to decimal degrees."""
    return value / 1e7


def resolve_node_latlng(nv: dict | None) -> tuple[float | None, float | None]:
    """Resolve a node's decimal-degree (lat, lng) from its NV properties.

    Takes the NV view rather than the NodeConfig, because position lives
    in the per-property sync table. Build the argument with
    ``node_queries.get_position_nv_view(store, node_id)``, which
    resolves ``node.lat``/``lon`` to the operator's stored target and falls
    back to the device's reported value only where no target is stored.

    Do not build it with ``get_nv_view``. That is the general reported-first
    rule -- right for a mode or a threshold, where the interesting fact is
    what the device is actually doing, and wrong here. A map marker is a
    placement someone made deliberately; the device's own GPS is a measurement
    of where the hardware happens to be sitting, metres off at best and free
    to wander while the gateway is not enforcing anything.

    node.lat (key 17) / node.lon (key 18) are INT32 decimicrodegrees
    (degrees * 1e7, init_value=0). Returns decimal degrees, or (None, None)
    when no usable position is stored.

    Note the key/field naming: the mesh uses "lon"; the returned tuple's
    second element is the DTO's "lng".

    Resolution rules (applied in order):
      1. node = (nv or {}).get("node"); non-dict (including None, strings,
         lists) is treated as missing -> (None, None)
      2. lat_raw / lon_raw from node
      3. either axis missing -> (None, None)  (a single axis is not a position)
      4. lat_raw == 0 and lon_raw == 0 -> (None, None)  (firmware init_value /
         "zeroed" sentinel; Null Island is never a real site). A single
         zeroed axis with a real other axis is treated as a real coordinate.
      5. otherwise -> (lat_raw / 1e7, lon_raw / 1e7) as floats
    """
    raw_node_props = (nv or {}).get(NODE_SET)
    node_props = raw_node_props if isinstance(raw_node_props, dict) else {}
    lat_raw = node_props.get("lat")
    lon_raw = node_props.get("lon")

    if lat_raw is None or lon_raw is None:
        return (None, None)
    if lat_raw == 0 and lon_raw == 0:
        return (None, None)

    return (_decimicrodegrees_to_degrees(lat_raw), _decimicrodegrees_to_degrees(lon_raw))
