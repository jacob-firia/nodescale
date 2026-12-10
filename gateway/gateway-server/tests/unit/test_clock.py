# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the shared clock module."""

from datetime import UTC, datetime, timedelta

import pytest

from src.core.shared.clock import SystemClock, TestClock, epoch, now, reset_clock, set_clock, sleep


@pytest.mark.unit
class TestSystemClock:
    """SystemClock delegates to real time."""

    def test_now_returns_utc_datetime(self) -> None:
        clock = SystemClock()
        result = clock.now()
        assert isinstance(result, datetime)
        assert result.tzinfo is UTC

    def test_epoch_returns_float(self) -> None:
        clock = SystemClock()
        result = clock.epoch()
        assert isinstance(result, float)
        assert result > 0

    def test_now_and_epoch_agree(self) -> None:
        clock = SystemClock()
        t = clock.epoch()
        dt = clock.now()
        # They should be within 10ms of each other
        assert abs(dt.timestamp() - t) < 0.01

    @pytest.mark.asyncio
    async def test_sleep_completes(self) -> None:
        clock = SystemClock()
        await clock.sleep(0.01)  # Just verify it doesn't crash


@pytest.mark.unit
class TestTestClock:
    """TestClock is fully controllable."""

    def test_initial_epoch(self) -> None:
        clock = TestClock(start=1000.0)
        assert clock.epoch() == 1000.0

    def test_initial_now(self) -> None:
        clock = TestClock(start=1000.0)
        expected = datetime.fromtimestamp(1000.0, tz=UTC)
        assert clock.now() == expected

    def test_advance_moves_both(self) -> None:
        clock = TestClock(start=1000.0)
        clock.advance(60.0)
        assert clock.epoch() == 1060.0
        expected = datetime.fromtimestamp(1060.0, tz=UTC)
        assert clock.now() == expected

    def test_advance_by_timedelta(self) -> None:
        clock = TestClock(start=1000.0)
        clock.advance_by(timedelta(hours=1))
        assert clock.epoch() == 4600.0

    @pytest.mark.asyncio
    async def test_sleep_is_instant(self) -> None:
        clock = TestClock(start=1000.0)
        await clock.sleep(3600.0)  # 1 hour sleep completes instantly
        # Time does NOT auto-advance — test controls it
        assert clock.epoch() == 1000.0

    @pytest.mark.asyncio
    async def test_sleep_with_auto_advance(self) -> None:
        clock = TestClock(start=1000.0, auto_advance_sleep=True)
        await clock.sleep(60.0)
        assert clock.epoch() == 1060.0

    def test_set_time(self) -> None:
        clock = TestClock(start=1000.0)
        target = datetime(2026, 6, 15, 12, 0, 0, tzinfo=UTC)
        clock.set_time(target)
        assert clock.now() == target
        assert clock.epoch() == target.timestamp()


@pytest.mark.unit
class TestModuleLevelAPI:
    """Module-level convenience functions use the singleton."""

    def setup_method(self) -> None:
        reset_clock()

    def teardown_method(self) -> None:
        reset_clock()

    def test_default_is_system_clock(self) -> None:
        result = now()
        assert isinstance(result, datetime)
        assert result.tzinfo is UTC

    def test_set_clock_overrides(self) -> None:
        test_clock = TestClock(start=1000.0)
        set_clock(test_clock)
        assert epoch() == 1000.0

    def test_reset_clock_restores_system(self) -> None:
        set_clock(TestClock(start=1000.0))
        reset_clock()
        # Should be back to real time (way past epoch 1000)
        assert epoch() > 1_000_000_000

    @pytest.mark.asyncio
    async def test_module_sleep(self) -> None:
        test_clock = TestClock(start=1000.0)
        set_clock(test_clock)
        await sleep(3600.0)  # Instant with TestClock
