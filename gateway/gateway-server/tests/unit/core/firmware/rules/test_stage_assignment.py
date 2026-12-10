# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for stage assignment pure rules."""

from typing import Any

import pytest

from src.core.firmware.rules.firmware_rules import (
    compute_stage_device_counts,
    compute_success_rate,
    strip_empty_stages,
)

# ============================================================================
# compute_stage_device_counts
# ============================================================================


class TestComputeStageDeviceCounts:
    @pytest.mark.unit
    def test_balanced_100_devices(self) -> None:
        counts = compute_stage_device_counts(100, [5, 25, 100])
        assert counts == [5, 20, 75]

    @pytest.mark.unit
    def test_balanced_1_device(self) -> None:
        counts = compute_stage_device_counts(1, [5, 25, 100])
        assert counts == [1, 0, 0]

    @pytest.mark.unit
    def test_conservative_3_devices(self) -> None:
        counts = compute_stage_device_counts(3, [5, 15, 35, 65, 100])
        # ceil(3*5/100)=1, ceil(3*15/100)=1, ceil(3*35/100)=2, ceil(3*65/100)=2, ceil(3*100/100)=3
        # per-stage: 1, 0, 1, 0, 1
        assert counts == [1, 0, 1, 0, 1]

    @pytest.mark.unit
    def test_all_at_once(self) -> None:
        counts = compute_stage_device_counts(50, [100])
        assert counts == [50]

    @pytest.mark.unit
    def test_zero_devices(self) -> None:
        counts = compute_stage_device_counts(0, [5, 25, 100])
        assert counts == [0, 0, 0]

    @pytest.mark.unit
    @pytest.mark.parametrize(
        ("total", "percentages"),
        [
            (1, [5, 25, 100]),
            (2, [5, 25, 100]),
            (3, [5, 15, 35, 65, 100]),
            (10, [10, 50, 100]),
            (100, [5, 25, 100]),
            (7, [5, 100]),
        ],
    )
    def test_sum_equals_total(self, total: Any, percentages: Any) -> None:
        counts = compute_stage_device_counts(total, percentages)
        assert sum(counts) == total

    @pytest.mark.unit
    def test_aggressive_2_devices(self) -> None:
        counts = compute_stage_device_counts(2, [25, 100])
        assert counts == [1, 1]


# ============================================================================
# strip_empty_stages
# ============================================================================


class TestStripEmptyStages:
    @pytest.mark.unit
    def test_no_empties_is_identity(self) -> None:
        pcts, counts = strip_empty_stages([5, 25, 100], [1, 4, 5])
        assert pcts == [5, 25, 100]
        assert counts == [1, 4, 5]

    @pytest.mark.unit
    def test_middle_empties_removed(self) -> None:
        pcts, counts = strip_empty_stages([5, 25, 100], [1, 0, 0])
        assert pcts == [100]
        assert counts == [1]

    @pytest.mark.unit
    def test_all_empty_except_first(self) -> None:
        pcts, counts = strip_empty_stages([5, 15, 35, 65, 100], [1, 0, 1, 0, 1])
        assert pcts == [5, 35, 100]
        assert counts == [1, 1, 1]

    @pytest.mark.unit
    def test_ensures_last_is_100(self) -> None:
        pcts, counts = strip_empty_stages([10, 50, 100], [2, 3, 0])
        assert pcts == [10, 100]
        assert counts == [2, 3]
        assert pcts[-1] == 100

    @pytest.mark.unit
    def test_empty_input(self) -> None:
        pcts, counts = strip_empty_stages([], [])
        assert pcts == []
        assert counts == []


# ============================================================================
# compute_success_rate
# ============================================================================


class TestComputeSuccessRate:
    @pytest.mark.unit
    def test_zero_total_returns_100(self) -> None:
        assert compute_success_rate(0, 0) == 100.0

    @pytest.mark.unit
    def test_normal_case(self) -> None:
        assert compute_success_rate(8, 10) == 80.0

    @pytest.mark.unit
    def test_all_completed(self) -> None:
        assert compute_success_rate(5, 5) == 100.0

    @pytest.mark.unit
    def test_none_completed(self) -> None:
        assert compute_success_rate(0, 5) == 0.0

    @pytest.mark.unit
    def test_partial(self) -> None:
        assert compute_success_rate(1, 3) == pytest.approx(33.333, rel=1e-2)
