# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for HourlyBucket."""

from datetime import UTC, datetime

import pytest

from src.core.devices.rules.field_summary_bucket import HourlyBucket

pytestmark = pytest.mark.unit


class TestHourlyBucket:
    """Tests for HourlyBucket accumulation logic."""

    def test_update_with_valid_temps(self) -> None:
        """update with valid temps sets max/min/count correctly."""
        bucket = HourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        bucket.update([20.0, 25.0, 30.0])

        assert bucket.max_temp == 30.0
        assert bucket.min_temp == 20.0
        assert bucket.count == 1
        assert bucket.avg_temp == pytest.approx(25.0)

    def test_accumulates_across_multiple_updates(self) -> None:
        """Multiple updates accumulate average-of-averages."""
        bucket = HourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        bucket.update([10.0, 20.0])  # avg=15.0, max=20, min=10
        bucket.update([30.0, 40.0])  # avg=35.0, max=40, min=10

        assert bucket.max_temp == 40.0
        assert bucket.min_temp == 10.0
        assert bucket.count == 2
        # average-of-averages: (15 + 35) / 2 = 25
        assert bucket.avg_temp == pytest.approx(25.0)

    def test_skips_nan_and_none(self) -> None:
        """NaN and None values are filtered out."""
        bucket = HourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        bucket.update([10.0, float("nan"), None, 30.0])  # type: ignore[list-item]

        assert bucket.max_temp == 30.0
        assert bucket.min_temp == 10.0
        assert bucket.count == 1

    def test_empty_list_no_update(self) -> None:
        """Empty list does not update the bucket."""
        bucket = HourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        bucket.update([])

        assert bucket.max_temp is None
        assert bucket.min_temp is None
        assert bucket.count == 0

    def test_to_dict_format(self) -> None:
        """to_dict exports with hours_ago and rounded values."""
        bucket = HourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        bucket.update([20.123, 30.456])

        result = bucket.to_dict(hours_ago=5)

        assert result["hours_ago"] == 5
        assert result["max_temp"] == 30.5
        assert result["min_temp"] == 20.1
        assert result["avg_temp"] == 25.3

    def test_to_dict_empty_bucket(self) -> None:
        """to_dict on empty bucket returns None values."""
        bucket = HourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))

        result = bucket.to_dict(hours_ago=3)

        assert result["hours_ago"] == 3
        assert result["max_temp"] is None
        assert result["min_temp"] is None
        assert result["avg_temp"] is None
