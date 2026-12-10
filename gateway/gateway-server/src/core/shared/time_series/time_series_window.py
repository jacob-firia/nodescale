# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Generic time-series window for fixed-size in-memory rolling buckets.

Implements the RRDtool pattern: a fixed number of time-aligned buckets
that automatically roll forward as time advances. Memory footprint is
constant regardless of data volume.

Bucket boundaries are sized by ``bucket_size_minutes`` (default 60). The
default reproduces the original hourly-bucket behavior; sub-hour values
(e.g. 5) are supported as long as they divide 60 evenly. Multi-hour
values (e.g. 120, 240) must be whole hours.

The window is laid out from the core clock (``src.core.shared.clock``), the
same clock that stamps the readings put into it. Under a test clock the
buckets therefore sit at the test's time, not the host's, and a reading
stamped "now" lands in the newest bucket.

Usage:
    # Hourly buckets covering 24 hours
    window = TimeSeriesWindow(num_buckets=24, bucket_factory=MyBucket)

    # 5-minute buckets covering 24 hours
    fine = TimeSeriesWindow(
        num_buckets=288,
        bucket_factory=MyBucket,
        bucket_size_minutes=5,
    )

    bucket = window.get_bucket(timestamp)  # Returns bucket, rolling if needed
    bucket.update(data)                    # Metric-specific update
    all_data = window.get_all()            # Returns buckets oldest-first
"""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Generic, Optional, Protocol, TypeVar

from src.core.shared import clock

log = logging.getLogger(__name__)


class HasHourTimestamp(Protocol):
    """Protocol for bucket types stored in :class:`TimeSeriesWindow`.

    The attribute is named ``hour_timestamp`` for historical reasons (the
    original window only supported hourly buckets). For sub-hour windows the
    same attribute simply holds the bucket-boundary timestamp.
    """

    hour_timestamp: datetime


B = TypeVar("B", bound=HasHourTimestamp)


class TimeSeriesWindow(Generic[B]):
    """Fixed-size rolling window of time-aligned buckets.

    Type parameter B must have a ``hour_timestamp: datetime`` attribute (see
    :class:`HasHourTimestamp`). The bucket_factory callable receives a
    bucket-aligned UTC datetime and returns a new bucket instance.

    Memory: O(num_buckets) -- constant, never grows.
    """

    def __init__(
        self,
        num_buckets: int,
        bucket_factory: Callable[[datetime], B],
        bucket_size_minutes: int = 60,
    ):
        if num_buckets < 1:
            raise ValueError(f"num_buckets must be >= 1, got {num_buckets}")
        if bucket_size_minutes < 1:
            raise ValueError(f"bucket_size_minutes must be >= 1, got {bucket_size_minutes}")
        # Sub-hour: must divide 60 evenly so buckets align inside each hour.
        # Multi-hour: must be a whole multiple of 60.
        if bucket_size_minutes < 60 and 60 % bucket_size_minutes != 0:
            raise ValueError("bucket_size_minutes < 60 must divide 60 evenly, got " f"{bucket_size_minutes}")
        if bucket_size_minutes > 60 and bucket_size_minutes % 60 != 0:
            raise ValueError("bucket_size_minutes > 60 must be a multiple of 60, got " f"{bucket_size_minutes}")

        self._num_buckets = num_buckets
        self._factory = bucket_factory
        self._bucket_size_minutes = bucket_size_minutes
        self._bucket_seconds = bucket_size_minutes * 60
        self._buckets: list[B] = []
        self._initialize(clock.now())

    def _truncate_to_bucket(self, timestamp: datetime) -> datetime:
        """Floor ``timestamp`` to the start of its bucket boundary."""
        if self._bucket_size_minutes >= 60:
            hours_per_bucket = self._bucket_size_minutes // 60
            hour_floor = (timestamp.hour // hours_per_bucket) * hours_per_bucket
            return timestamp.replace(hour=hour_floor, minute=0, second=0, microsecond=0)
        # Sub-hour boundary (e.g. 5-minute)
        minute_floor = (timestamp.minute // self._bucket_size_minutes) * self._bucket_size_minutes
        return timestamp.replace(minute=minute_floor, second=0, microsecond=0)

    def _initialize(self, now: datetime) -> None:
        """Create initial bucket array aligned to bucket boundaries."""
        current = self._truncate_to_bucket(now)
        self._buckets = []
        for i in range(self._num_buckets):
            buckets_ago = (self._num_buckets - 1) - i
            ts = current - timedelta(minutes=self._bucket_size_minutes * buckets_ago)
            self._buckets.append(self._factory(ts))

    def get_bucket(self, timestamp: datetime) -> Optional[B]:
        """Get the bucket for a timestamp, rolling forward if needed.

        If the timestamp is ahead of the current window, buckets roll
        forward automatically. If the timestamp is behind the window,
        returns None.

        Args:
            timestamp: The time to look up (truncated to bucket boundary)

        Returns:
            The matching bucket, or None if timestamp is outside the window
        """
        report_ts = self._truncate_to_bucket(timestamp)
        latest_ts = self._buckets[-1].hour_timestamp

        if report_ts > latest_ts:
            self._roll(report_ts)

        # Direct lookup by offset from the window start
        oldest_ts = self._buckets[0].hour_timestamp
        offset_seconds = (report_ts - oldest_ts).total_seconds()
        offset_buckets = int(offset_seconds // self._bucket_seconds)

        if offset_buckets < 0 or offset_buckets >= self._num_buckets:
            return None

        return self._buckets[offset_buckets]

    def get_all(self) -> list[B]:
        """Return all buckets in order (oldest first)."""
        return list(self._buckets)

    def _roll(self, target_ts: datetime) -> None:
        """Roll buckets forward to include target_ts."""
        latest_ts = self._buckets[-1].hour_timestamp
        gap_seconds = (target_ts - latest_ts).total_seconds()
        buckets_to_roll = int(gap_seconds // self._bucket_seconds)

        if buckets_to_roll <= 0:
            return

        if buckets_to_roll >= self._num_buckets:
            # Complete reset
            self._initialize(target_ts)
        else:
            # Slice off oldest, append new
            self._buckets = self._buckets[buckets_to_roll:]
            for i in range(buckets_to_roll):
                new_ts = latest_ts + timedelta(minutes=self._bucket_size_minutes * (i + 1))
                self._buckets.append(self._factory(new_ts))
