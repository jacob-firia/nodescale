# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""TimeSeriesWindow lays out its buckets on the core clock, not the host's.

The readings put into a window are stamped by the core clock
(``src.core.shared.clock``). A window laid out from the host's clock instead
sits years away from them under a test clock, and every reading falls outside
it: the hourly trends come back empty.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from src.core.shared.clock import TestClock, reset_clock, set_clock
from src.core.shared.time_series.time_series_window import TimeSeriesWindow

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.unit

# Years before any host's today, and not on a bucket boundary.
_TEST_NOW = datetime(2023, 11, 14, 22, 17, 31, tzinfo=UTC)


@dataclass
class _Bucket:
    hour_timestamp: datetime


@pytest.fixture
def core_clock() -> Iterator[TestClock]:
    test_clock = TestClock()
    test_clock.set_time(_TEST_NOW)
    set_clock(test_clock)
    try:
        yield test_clock
    finally:
        reset_clock()


def test_the_newest_bucket_is_the_core_clocks_hour(core_clock: TestClock) -> None:
    window = TimeSeriesWindow(num_buckets=24, bucket_factory=_Bucket)

    assert window.get_all()[-1].hour_timestamp == datetime(2023, 11, 14, 22, tzinfo=UTC)
    assert window.get_all()[0].hour_timestamp == datetime(2023, 11, 13, 23, tzinfo=UTC)


def test_a_reading_stamped_by_the_core_clock_lands_in_the_newest_bucket(core_clock: TestClock) -> None:
    window = TimeSeriesWindow(num_buckets=24, bucket_factory=_Bucket)

    assert window.get_bucket(core_clock.now()) is window.get_all()[-1]


def test_sub_hour_buckets_follow_the_core_clock(core_clock: TestClock) -> None:
    window = TimeSeriesWindow(num_buckets=12, bucket_factory=_Bucket, bucket_size_minutes=5)

    assert window.get_all()[-1].hour_timestamp == datetime(2023, 11, 14, 22, 15, tzinfo=UTC)
