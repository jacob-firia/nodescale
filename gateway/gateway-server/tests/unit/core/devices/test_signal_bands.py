# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""One band system for signal strength, shared with the frontend.

Banding raw dBm on the server and the percent curve in the frontend would
disagree at the boundary that matters: one link could read "medium" on the
server and green on the map.

The bands sit on the percent pipeline at 60 / 35, because that curve is the
recorded spec and it is what the product displays. These
tests pin the boundaries in dBm — the unit an operator reads off a console —
so a future edit to either the curve or the thresholds has to face what it
does to the field's idea of a good link.
"""

from __future__ import annotations

import pytest

from src.core.devices.entities.node_entity import rssi_to_percent
from src.core.devices.rules.topology_rules import (
    FAIR_SIGNAL_PCT,
    GOOD_SIGNAL_PCT,
    classify_rssi,
)


class TestBoundaries:
    """Where the bands actually fall, in dBm."""

    @pytest.mark.parametrize("rssi", [-40, -50, -60, -65, -70])
    def test_good_reaches_down_to_minus_70(self, rssi: int) -> None:
        assert classify_rssi(rssi) == "good"

    @pytest.mark.parametrize("rssi", [-71, -75, -80, -86])
    def test_medium_spans_minus_71_to_minus_86(self, rssi: int) -> None:
        assert classify_rssi(rssi) == "medium"

    @pytest.mark.parametrize("rssi", [-87, -90, -95, -120])
    def test_poor_starts_at_minus_87(self, rssi: int) -> None:
        assert classify_rssi(rssi) == "poor"

    def test_minus_80_is_not_the_edge_of_poor(self) -> None:
        """On the curve -80 dBm is 47% — squarely mid-range, and seven dB of
        headroom from weak."""
        assert classify_rssi(-80) == "medium"


class TestTheBandsFollowTheCurve:
    """The thresholds are percentages, not a second hardcoded dBm ladder."""

    @pytest.mark.parametrize("rssi", range(-95, -39, 5))
    def test_classification_agrees_with_the_percentage(self, rssi: int) -> None:
        pct = rssi_to_percent(rssi)
        assert pct is not None
        expected = "good" if pct >= GOOD_SIGNAL_PCT else "medium" if pct >= FAIR_SIGNAL_PCT else "poor"
        assert classify_rssi(rssi) == expected

    def test_the_thresholds_are_the_agreed_numbers(self) -> None:
        """The agreed bands, and the numbers a legend has to print."""
        assert (GOOD_SIGNAL_PCT, FAIR_SIGNAL_PCT) == (60, 35)
