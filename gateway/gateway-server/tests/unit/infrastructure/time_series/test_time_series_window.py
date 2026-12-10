# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for TimeSeriesWindow."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest

from src.core.shared.time_series.time_series_window import TimeSeriesWindow

pytestmark = pytest.mark.unit


@dataclass
class StubBucket:
    """Minimal bucket for testing the window mechanics."""

    hour_timestamp: datetime
    value: float = 0.0

    def add(self, v: float) -> None:
        self.value += v


def make_stub(ts: datetime) -> StubBucket:
    return StubBucket(hour_timestamp=ts)


class TestTimeSeriesWindowInit:
    """Test initialization."""

    def test_creates_correct_number_of_buckets(self) -> None:
        window = TimeSeriesWindow(num_buckets=24, bucket_factory=make_stub)
        assert len(window.get_all()) == 24

    def test_creates_custom_number_of_buckets(self) -> None:
        window = TimeSeriesWindow(num_buckets=12, bucket_factory=make_stub)
        assert len(window.get_all()) == 12

    def test_buckets_are_hour_aligned(self) -> None:
        window = TimeSeriesWindow(num_buckets=24, bucket_factory=make_stub)
        for bucket in window.get_all():
            assert bucket.hour_timestamp.minute == 0
            assert bucket.hour_timestamp.second == 0
            assert bucket.hour_timestamp.microsecond == 0

    def test_buckets_ordered_oldest_first(self) -> None:
        window = TimeSeriesWindow(num_buckets=24, bucket_factory=make_stub)
        buckets = window.get_all()
        for i in range(len(buckets) - 1):
            assert buckets[i].hour_timestamp < buckets[i + 1].hour_timestamp

    def test_latest_bucket_is_current_hour(self) -> None:
        window = TimeSeriesWindow(num_buckets=24, bucket_factory=make_stub)
        now = datetime.now(UTC)
        current_hour = now.replace(minute=0, second=0, microsecond=0)
        assert window.get_all()[-1].hour_timestamp == current_hour

    def test_oldest_bucket_is_n_minus_1_hours_ago(self) -> None:
        window = TimeSeriesWindow(num_buckets=24, bucket_factory=make_stub)
        now = datetime.now(UTC)
        current_hour = now.replace(minute=0, second=0, microsecond=0)
        expected_oldest = current_hour - timedelta(hours=23)
        assert window.get_all()[0].hour_timestamp == expected_oldest


class TestTimeSeriesWindowLookup:
    """Test get_bucket() lookup."""

    def test_get_bucket_current_hour(self) -> None:
        window = TimeSeriesWindow(num_buckets=24, bucket_factory=make_stub)
        now = datetime.now(UTC)
        bucket = window.get_bucket(now)
        assert bucket is not None

    def test_get_bucket_truncates_to_hour(self) -> None:
        """Timestamps within the same hour return the same bucket."""
        window = TimeSeriesWindow(num_buckets=24, bucket_factory=make_stub)
        now = datetime.now(UTC)
        current_hour = now.replace(minute=0, second=0, microsecond=0)

        b1 = window.get_bucket(current_hour)
        b2 = window.get_bucket(current_hour + timedelta(minutes=30))
        b3 = window.get_bucket(current_hour + timedelta(minutes=59, seconds=59))
        assert b1 is b2 is b3

    def test_get_bucket_outside_window_returns_none(self) -> None:
        window = TimeSeriesWindow(num_buckets=24, bucket_factory=make_stub)
        old = datetime.now(UTC) - timedelta(hours=25)
        assert window.get_bucket(old) is None

    def test_get_bucket_rolls_forward_on_future_timestamp(self) -> None:
        window = TimeSeriesWindow(num_buckets=24, bucket_factory=make_stub)
        now = datetime.now(UTC)

        # Mutate current bucket so we can track it
        current = window.get_bucket(now)
        assert current is not None
        current.add(42.0)

        # Advance 2 hours
        future = now + timedelta(hours=2)
        future_bucket = window.get_bucket(future)

        # Window should have rolled; future bucket is fresh
        assert future_bucket is not None
        assert future_bucket.value == 0.0
        assert len(window.get_all()) == 24

        # Old data should still be in hours_ago=2 bucket
        all_buckets = window.get_all()
        bucket_2h_ago = all_buckets[-3]  # -1 is current, -2 is 1h ago, -3 is 2h ago
        assert bucket_2h_ago.value == 42.0


class TestTimeSeriesWindowRolling:
    """Test bucket rolling behavior."""

    def test_roll_maintains_bucket_count(self) -> None:
        window = TimeSeriesWindow(num_buckets=24, bucket_factory=make_stub)
        future = datetime.now(UTC) + timedelta(hours=5)
        window.get_bucket(future)
        assert len(window.get_all()) == 24

    def test_roll_preserves_data_in_retained_buckets(self) -> None:
        window = TimeSeriesWindow(num_buckets=24, bucket_factory=make_stub)
        now = datetime.now(UTC)

        # Write data to current bucket
        bucket = window.get_bucket(now)
        assert bucket is not None
        bucket.add(99.0)

        # Roll forward 1 hour
        future = now + timedelta(hours=1)
        window.get_bucket(future)

        # Original bucket should still have data (now at index -2)
        all_buckets = window.get_all()
        assert all_buckets[-2].value == 99.0

    def test_full_reset_on_24h_gap(self) -> None:
        window = TimeSeriesWindow(num_buckets=24, bucket_factory=make_stub)
        now = datetime.now(UTC)

        bucket = window.get_bucket(now)
        assert bucket is not None
        bucket.add(99.0)

        # Advance 24 hours -- complete reset
        future = now + timedelta(hours=24)
        window.get_bucket(future)

        # All buckets should be fresh
        assert all(b.value == 0.0 for b in window.get_all())

    def test_full_reset_on_multi_day_gap(self) -> None:
        window = TimeSeriesWindow(num_buckets=24, bucket_factory=make_stub)
        now = datetime.now(UTC)

        bucket = window.get_bucket(now)
        assert bucket is not None
        bucket.add(99.0)

        future = now + timedelta(hours=48)
        window.get_bucket(future)

        assert all(b.value == 0.0 for b in window.get_all())

    def test_no_roll_for_same_hour(self) -> None:
        """Multiple lookups in the same hour don't roll."""
        window = TimeSeriesWindow(num_buckets=24, bucket_factory=make_stub)
        # Use a fixed timestamp at minute 0 to avoid crossing hour boundaries
        now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)

        b1 = window.get_bucket(now)
        assert b1 is not None
        b1.add(1.0)

        b2 = window.get_bucket(now + timedelta(minutes=30))
        assert b2 is not None
        assert b2.value == 1.0  # Same bucket, data preserved


class TestTimeSeriesWindowSubHour:
    """Tests for sub-hour bucket sizes (e.g. 5-minute buckets)."""

    def test_five_minute_window_creates_correct_count(self) -> None:
        window = TimeSeriesWindow(num_buckets=288, bucket_factory=make_stub, bucket_size_minutes=5)
        assert len(window.get_all()) == 288

    def test_five_minute_buckets_aligned_to_five_minute_boundaries(self) -> None:
        window = TimeSeriesWindow(num_buckets=12, bucket_factory=make_stub, bucket_size_minutes=5)
        for bucket in window.get_all():
            assert bucket.hour_timestamp.minute % 5 == 0
            assert bucket.hour_timestamp.second == 0
            assert bucket.hour_timestamp.microsecond == 0

    def test_five_minute_buckets_are_five_minutes_apart(self) -> None:
        window = TimeSeriesWindow(num_buckets=12, bucket_factory=make_stub, bucket_size_minutes=5)
        buckets = window.get_all()
        for i in range(len(buckets) - 1):
            delta = buckets[i + 1].hour_timestamp - buckets[i].hour_timestamp
            assert delta == timedelta(minutes=5)

    def test_five_minute_oldest_bucket_is_n_minus_1_intervals_ago(self) -> None:
        window = TimeSeriesWindow(num_buckets=12, bucket_factory=make_stub, bucket_size_minutes=5)
        now = datetime.now(UTC)
        current_minute_floor = (now.minute // 5) * 5
        current_bucket = now.replace(minute=current_minute_floor, second=0, microsecond=0)
        expected_oldest = current_bucket - timedelta(minutes=5 * 11)
        assert window.get_all()[0].hour_timestamp == expected_oldest

    def test_get_bucket_truncates_to_five_minutes(self) -> None:
        """Timestamps within the same 5-minute window return the same bucket."""
        window = TimeSeriesWindow(num_buckets=12, bucket_factory=make_stub, bucket_size_minutes=5)
        # Pick a known 5-minute boundary
        anchor = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)

        b1 = window.get_bucket(anchor + timedelta(minutes=15))
        b2 = window.get_bucket(anchor + timedelta(minutes=17, seconds=30))
        b3 = window.get_bucket(anchor + timedelta(minutes=19, seconds=59))
        assert b1 is b2 is b3

    def test_get_bucket_separates_adjacent_five_minute_windows(self) -> None:
        window = TimeSeriesWindow(num_buckets=12, bucket_factory=make_stub, bucket_size_minutes=5)
        anchor = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)

        b1 = window.get_bucket(anchor + timedelta(minutes=10))
        b2 = window.get_bucket(anchor + timedelta(minutes=15))
        assert b1 is not None
        assert b2 is not None
        assert b1 is not b2

    def test_five_minute_roll_forward(self) -> None:
        window = TimeSeriesWindow(num_buckets=12, bucket_factory=make_stub, bucket_size_minutes=5)
        # Anchor on the window's current latest bucket so a +10m advance
        # actually rolls the window forward by two buckets.
        latest_ts = window.get_all()[-1].hour_timestamp

        current = window.get_bucket(latest_ts)
        assert current is not None
        current.add(7.0)

        # Advance 10 minutes past the latest -- forces a 2-bucket roll
        future = latest_ts + timedelta(minutes=10)
        future_bucket = window.get_bucket(future)
        assert future_bucket is not None
        assert future_bucket.value == 0.0
        assert len(window.get_all()) == 12

        # After roll: -1 is future (latest_ts+10m), -2 is +5m, -3 is latest_ts (our 7.0)
        assert window.get_all()[-3].value == 7.0

    def test_full_reset_on_window_size_gap(self) -> None:
        """Skipping past the entire window resets all buckets."""
        window = TimeSeriesWindow(num_buckets=12, bucket_factory=make_stub, bucket_size_minutes=5)
        anchor = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)

        b = window.get_bucket(anchor)
        assert b is not None
        b.add(99.0)

        # Skip past 12 × 5 = 60 minutes
        future = anchor + timedelta(minutes=60)
        window.get_bucket(future)

        assert all(bk.value == 0.0 for bk in window.get_all())

    def test_rejects_invalid_sub_hour_size(self) -> None:
        """7 minutes does not divide 60 evenly."""
        with pytest.raises(ValueError, match="must divide 60 evenly"):
            TimeSeriesWindow(num_buckets=10, bucket_factory=make_stub, bucket_size_minutes=7)

    def test_rejects_invalid_multi_hour_size(self) -> None:
        """90 minutes is not a whole multiple of 60."""
        with pytest.raises(ValueError, match="must be a multiple of 60"):
            TimeSeriesWindow(num_buckets=10, bucket_factory=make_stub, bucket_size_minutes=90)

    def test_rejects_zero_bucket_size(self) -> None:
        with pytest.raises(ValueError, match="must be >= 1"):
            TimeSeriesWindow(num_buckets=10, bucket_factory=make_stub, bucket_size_minutes=0)

    def test_default_size_is_hourly_for_backward_compat(self) -> None:
        """Default bucket_size_minutes still produces hourly buckets."""
        window = TimeSeriesWindow(num_buckets=24, bucket_factory=make_stub)
        for bucket in window.get_all():
            assert bucket.hour_timestamp.minute == 0
