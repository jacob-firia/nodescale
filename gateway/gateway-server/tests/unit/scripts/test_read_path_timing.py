# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The read-path timing script reports a route's cost net of the network and the fixed request cost.

Both numbers it reports are differences of two timings taken a moment apart, so
the arithmetic is what a reader trusts when comparing a gateway before and after
a change. These pin it.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "load"))

from read_path_timing import marginals, per_vm_ms


class TestMarginals:
    def test_each_round_subtracts_its_own_health_read(self) -> None:
        # The round trip drifts from 90 to 140 ms; the route's own cost stays 10 ms.
        rows = [
            {"health": 90.0, "kpi": 100.0},
            {"health": 140.0, "kpi": 150.0},
            {"health": 95.0, "kpi": 105.0},
        ]

        assert marginals(rows) == {"kpi": 10.0}

    def test_the_median_ignores_one_slow_round(self) -> None:
        rows = [
            {"health": 90.0, "kpi": 100.0},
            {"health": 90.0, "kpi": 400.0},
            {"health": 90.0, "kpi": 102.0},
        ]

        assert marginals(rows) == {"kpi": 12.0}


class TestPerViewModel:
    def test_the_paired_difference_is_shared_by_the_extra_view_models(self) -> None:
        # One view model costs 100 ms with the round trip; seven cost 106.
        pairs = [(100.0, 106.0), (101.0, 107.0), (99.0, 105.0)]

        assert per_vm_ms(pairs, fleet_size=7) == pytest.approx(1.0)

    def test_a_fleet_of_one_has_no_extra_view_model_to_price(self) -> None:
        assert per_vm_ms([(100.0, 100.0)], fleet_size=1) is None
