# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for resolve_node_latlng (geo.py).

The resolver converts node.lat / node.lon decimicrodegree integers
(degrees * 1e7, init_value=0) into decimal-degree floats, returning
(None, None) when no usable position is stored.

It takes the effective NV view — what the device reported, falling back to
what an operator asked for. Most of these cases are about surviving malformed
input: the view is assembled from stored per-property rows, and a corrupt
one must leave the device unplaced rather than break the device list.
"""

from __future__ import annotations

import pytest

from src.core.devices.rules.geo import resolve_node_latlng
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


def _nv(view: dict | None) -> dict | None:
    """The effective NV view, as node_queries.get_nv_view would return it."""
    return view


def test_valid_position_divides_by_1e7() -> None:
    nv = _nv({NODE_SET: {"lat": 337500000, "lon": -1112000000}})
    assert resolve_node_latlng(nv) == (33.75, -111.2)


def test_node_set_absent_returns_none() -> None:
    nv = _nv({"pwr": {"vBat": 12.0}})
    assert resolve_node_latlng(nv) == (None, None)


def test_lat_present_lon_absent_returns_none() -> None:
    nv = _nv({NODE_SET: {"lat": 337500000}})
    assert resolve_node_latlng(nv) == (None, None)


def test_lon_present_lat_absent_returns_none() -> None:
    nv = _nv({NODE_SET: {"lon": -1112000000}})
    assert resolve_node_latlng(nv) == (None, None)


def test_zeroed_both_axes_returns_none() -> None:
    """(0, 0) is the firmware init_value / "zeroed" sentinel — Null Island
    is never a real site."""
    nv = _nv({NODE_SET: {"lat": 0, "lon": 0}})
    assert resolve_node_latlng(nv) == (None, None)


def test_single_zero_axis_is_real() -> None:
    """A single zeroed axis (lat==0 at the equator with a real lon) is a
    real coordinate, not the sentinel."""
    nv = _nv({NODE_SET: {"lat": 0, "lon": -1112000000}})
    assert resolve_node_latlng(nv) == (0.0, -111.2)


def test_empty_nv_view_returns_none() -> None:
    nv = _nv({})
    assert resolve_node_latlng(nv) == (None, None)


def test_none_nv_view_returns_none() -> None:
    """get_nv_view returns {} for an unknown node, but the (... or {})
    guard must survive a None too."""
    nv = _nv(None)
    assert resolve_node_latlng(nv) == (None, None)


def test_non_dict_node_props_returns_none() -> None:
    """A malformed node value (not a dict) must not raise."""
    nv = _nv({NODE_SET: None})
    assert resolve_node_latlng(nv) == (None, None)


def test_string_node_props_returns_none() -> None:
    """Corrupt DB JSON: a string value for node must not raise."""
    nv = _nv({NODE_SET: "garbage"})
    assert resolve_node_latlng(nv) == (None, None)
