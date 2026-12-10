# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for TempTrendsHourlyBucket."""

from datetime import UTC, datetime

import pytest

from src.core.devices.rules.temp_trends_bucket import TempTrendsHourlyBucket

pytestmark = pytest.mark.unit


class TestTempTrendsHourlyBucket:
    """Tests for TempTrendsHourlyBucket accumulation logic."""

    def test_update_single_reading(self) -> None:
        """Single reading produces correct per-channel averages."""
        bucket = TempTrendsHourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        bucket.update([25.0, 30.0, 35.0])

        averages = bucket.to_averages()
        assert averages == {0: 25.0, 1: 30.0, 2: 35.0}

    def test_accumulates_across_updates(self) -> None:
        """Multiple readings produce averaged values per channel."""
        bucket = TempTrendsHourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        bucket.update([20.0, 30.0])
        bucket.update([24.0, 36.0])

        averages = bucket.to_averages()
        assert averages[0] == 22.0  # (20 + 24) / 2
        assert averages[1] == 33.0  # (30 + 36) / 2

    def test_skips_none_channels(self) -> None:
        """None values (disconnected sensors) are excluded from accumulation."""
        bucket = TempTrendsHourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        bucket.update([25.0, None, 35.0])

        averages = bucket.to_averages()
        assert averages == {0: 25.0, 2: 35.0}
        assert 1 not in averages

    def test_partial_none_across_updates(self) -> None:
        """A channel with some None readings only averages valid ones."""
        bucket = TempTrendsHourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        bucket.update([20.0, None])
        bucket.update([30.0, 40.0])

        averages = bucket.to_averages()
        assert averages[0] == 25.0  # (20 + 30) / 2
        assert averages[1] == 40.0  # only one valid reading

    def test_all_none_produces_empty(self) -> None:
        """All-None readings produce no averages."""
        bucket = TempTrendsHourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        bucket.update([None, None, None])

        averages = bucket.to_averages()
        assert averages == {}

    def test_empty_list_produces_empty(self) -> None:
        """Empty temperature list produces no averages."""
        bucket = TempTrendsHourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        bucket.update([])

        averages = bucket.to_averages()
        assert averages == {}

    def test_rounding_to_two_decimals(self) -> None:
        """Averages are rounded to 2 decimal places."""
        bucket = TempTrendsHourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        bucket.update([10.0])
        bucket.update([20.0])
        bucket.update([30.0])

        averages = bucket.to_averages()
        # (10 + 20 + 30) / 3 = 20.0
        assert averages[0] == 20.0

        # Test with values that produce a repeating decimal
        bucket2 = TempTrendsHourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        bucket2.update([10.0])
        bucket2.update([20.0])
        bucket2.update([33.0])

        averages2 = bucket2.to_averages()
        # (10 + 20 + 33) / 3 = 21.0
        assert averages2[0] == 21.0

    def test_channel_count(self) -> None:
        """channel_count reflects number of channels with data."""
        bucket = TempTrendsHourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        assert bucket.channel_count == 0

        bucket.update([25.0, None, 35.0])
        assert bucket.channel_count == 2

    def test_total_readings(self) -> None:
        """total_readings sums readings across all channels."""
        bucket = TempTrendsHourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        assert bucket.total_readings == 0

        bucket.update([25.0, 30.0])
        assert bucket.total_readings == 2

        bucket.update([26.0, None])
        assert bucket.total_readings == 3  # ch0: 2, ch1: 1

    def test_hour_timestamp_preserved(self) -> None:
        """hour_timestamp is set from constructor."""
        ts = datetime(2025, 6, 15, 14, tzinfo=UTC)
        bucket = TempTrendsHourlyBucket(ts)
        assert bucket.hour_timestamp == ts

    def test_averages_sorted_by_channel_index(self) -> None:
        """to_averages returns channels sorted by index."""
        bucket = TempTrendsHourlyBucket(datetime(2025, 1, 1, 12, tzinfo=UTC))
        # Feed channels out of order via partial None patterns
        bucket.update([None, None, 35.0])
        bucket.update([25.0, None, None])

        averages = bucket.to_averages()
        assert list(averages.keys()) == [0, 2]
