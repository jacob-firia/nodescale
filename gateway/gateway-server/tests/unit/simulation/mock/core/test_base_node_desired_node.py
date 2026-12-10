# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for MockNode._process_desired_properties() — node location section.

Covers applying pushed node.lat/lon/elevation (RW_NV) so the node echoes them
back on its next report. This is what lets a property-set position reach SYNCED
on the mock instead of drifting to ``drift_unrecoverable`` — the device-echo the
site-map reposition flow (PUT /properties → nv_config → resolver) depends on.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from src.mesh.features_desc import NODE_SET


@pytest.mark.unit
class TestDesiredNodeLocation:
    def test_lat_lon_elevation_applied_and_reported(self, make_mock_node: Any) -> None:
        """Writing node.lat/lon/elevation updates node state and the next report.

        Values are the raw decimicrodegree (lat/lon) / mm (elevation) integers
        the wire carries — 400000000 == 40.0°.
        """
        node = make_mock_node()
        asyncio.run(
            node._process_desired_properties({NODE_SET: {"lat": 400000000, "lon": -400000000, "elevation": 250000}})
        )
        assert node.lat == 400000000
        assert node.lon == -400000000
        assert node.elevation == 250000

        data = node._generate_node_data()
        assert data["lat"] == 400000000
        assert data["lon"] == -400000000
        assert data["elevation"] == 250000

    def test_partial_write_leaves_other_axes_unchanged(self, make_mock_node: Any) -> None:
        """A lat-only write must not disturb the lon / elevation the node already holds."""
        node = make_mock_node()
        node.lon = -400000000
        node.elevation = 100000
        asyncio.run(node._process_desired_properties({NODE_SET: {"lat": 400000000}}))
        assert node.lat == 400000000
        assert node.lon == -400000000  # unchanged
        assert node.elevation == 100000  # unchanged

    def test_no_location_keys_leaves_position_untouched(self, make_mock_node: Any) -> None:
        """A node write with no lat/lon/elevation key must not change position."""
        node = make_mock_node()
        node.lat = 400000000
        node.lon = -400000000
        asyncio.run(node._process_desired_properties({NODE_SET: {"ledA1": True}}))
        assert node.lat == 400000000
        assert node.lon == -400000000
