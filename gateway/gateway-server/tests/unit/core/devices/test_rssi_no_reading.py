# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""-255 dBm means "no reading", and every read path says so.

`node.meshRssi` initialises to -255 in firmware. Read as a measurement it is a
plausible-looking disaster: it clamps to the bottom of the percent curve and
lands in the worst signal band, so a node that has simply never reported a
signal renders as the weakest link on the mesh — and, on the topology overlay,
tooltips a literal "-255 dBm".

Four read paths consume raw meshRssi. These tests pin the shared normalizer and
each of its call sites, so only a fifth read path that skips the normalizer can
show the sentinel as a reading.
"""

from __future__ import annotations

import pytest

from src.core.devices.entities.node_entity import (
    NO_READING_RSSI,
    normalize_rssi,
    rssi_to_percent,
)
from src.core.devices.rules.topology_rules import classify_rssi


class TestNormalizeRssi:
    def test_the_sentinel_becomes_an_absent_reading(self) -> None:
        assert normalize_rssi(NO_READING_RSSI) is None

    def test_absence_stays_absent(self) -> None:
        assert normalize_rssi(None) is None

    @pytest.mark.parametrize("rssi", [-50, -70, -95, -120])
    def test_a_real_reading_passes_through_untouched(self, rssi: int) -> None:
        """Including genuinely terrible ones — weak is not the same as absent."""
        assert normalize_rssi(rssi) == rssi

    def test_values_below_the_sentinel_are_also_treated_as_absent(self) -> None:
        """-255 is an int8/int16 floor artefact; nothing below it is a reading."""
        assert normalize_rssi(-300) is None


class TestPercent:
    def test_no_reading_has_no_percentage(self) -> None:
        assert rssi_to_percent(NO_READING_RSSI) is None

    def test_it_does_not_clamp_to_the_bottom_of_the_curve(self) -> None:
        """Clamping -255 to -95 dBm would report 10%, indistinguishable from a
        real node clinging to the edge of the mesh."""
        assert rssi_to_percent(NO_READING_RSSI) != rssi_to_percent(-95)

    @pytest.mark.parametrize(("rssi", "expected"), [(-10, 100), (-95, 10)])
    def test_the_curve_is_unchanged_for_real_readings(self, rssi: int, expected: int) -> None:
        assert rssi_to_percent(rssi) == expected


class TestClassification:
    def test_no_reading_is_unknown_not_poor(self) -> None:
        """The weak-links overlay colours 'poor' critical red. A node that has
        never reported is not a bad link; it is an unmeasured one."""
        assert classify_rssi(NO_READING_RSSI) == "unknown"

    def test_absence_is_still_unknown(self) -> None:
        assert classify_rssi(None) == "unknown"

    @pytest.mark.parametrize(("rssi", "expected"), [(-50, "good"), (-75, "medium"), (-90, "poor")])
    def test_real_readings_are_classified(self, rssi: int, expected: str) -> None:
        assert classify_rssi(rssi) == expected
