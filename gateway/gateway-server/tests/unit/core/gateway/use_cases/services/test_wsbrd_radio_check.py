# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for judging whether wsbrd came up on its new size.

Docker's start succeeds the moment the process runs, so every failure here is
one a plain "did the start return 204" check calls a success. Each test plays
a radio whose state is a function of the simulated time since the restart.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

import pytest

from src.core.gateway.ports import RadioInspection
from src.core.gateway.use_cases.services.wsbrd_radio_check import (
    CHECK_TIMEOUT_S,
    STABLE_FOR_S,
    check_radio_comes_up,
)
from src.core.shared.clock import TestClock, monotonic, reset_clock, set_clock
from src.mesh.border_router.wsbrd_dbus import WisunRunningValues

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

pytestmark = pytest.mark.unit


@dataclass
class _Moment:
    status: str = "running"
    restart_count: int = 0
    started_at: str = "2026-10-07T09:00:00Z"
    exit_code: int = 0
    size: Optional[str] = "LARGE"
    readable: bool = True


@dataclass
class _ScriptedRadio:
    """A wsbrd whose state at each read is ``script(seconds since the restart)``."""

    script: Callable[[float], _Moment]
    t0: float = field(default_factory=monotonic)
    reads: int = 0

    def _now(self) -> _Moment:
        return self.script(monotonic() - self.t0)

    async def inspect(self) -> Optional[RadioInspection]:
        self.reads += 1
        moment = self._now()
        if not moment.readable:
            return None
        return RadioInspection(
            status=moment.status,
            restarting=moment.status == "restarting",
            restart_count=moment.restart_count,
            started_at=moment.started_at,
            exit_code=moment.exit_code,
        )

    async def read_running(self) -> Optional[WisunRunningValues]:
        moment = self._now()
        if moment.status != "running" or moment.size is None:
            return None
        return WisunRunningValues(network_name="Lab-Net-3", size=moment.size)


@pytest.fixture(autouse=True)
def clock() -> Iterator[TestClock]:
    test_clock = TestClock(auto_advance_sleep=True)
    set_clock(test_clock)
    yield test_clock
    reset_clock()


async def _check(script: Callable[[float], _Moment], size: str = "LARGE"):
    radio = _ScriptedRadio(script)
    result = await check_radio_comes_up(radio, radio.read_running, size)
    return result, monotonic() - radio.t0


@pytest.mark.asyncio
async def test_a_good_start_passes_after_staying_up() -> None:
    result, elapsed = await _check(lambda t: _Moment(size="LARGE" if t >= 1 else None))
    assert result.ok
    assert result.running_size == "LARGE"
    # Up at 1 s, then StartedAt unchanged for the stability window.
    assert STABLE_FOR_S <= elapsed <= STABLE_FOR_S + 2


@pytest.mark.asyncio
async def test_a_crash_loop_fails_at_once() -> None:
    """wsbrd refuses the config; unless-stopped restarts it and the count climbs."""

    def script(t: float) -> _Moment:
        if t < 2:
            return _Moment(size=None)
        return _Moment(status="restarting", restart_count=1, exit_code=1, size=None)

    result, elapsed = await _check(script)
    assert result.outcome == "crash_loop"
    assert result.exit_code == 1
    assert elapsed < 4


@pytest.mark.asyncio
async def test_a_higher_restart_count_while_running_is_a_crash_loop() -> None:
    """Caught between two restarts, the container reads running with a higher count."""
    result, _ = await _check(lambda t: _Moment(size=None, restart_count=0 if t < 2 else 2))
    assert result.outcome == "crash_loop"


@pytest.mark.asyncio
async def test_exited_fails_at_once() -> None:
    result, elapsed = await _check(lambda t: _Moment(status="exited" if t >= 1 else "running", exit_code=1))
    assert result.outcome == "exited"
    assert result.exit_code == 1
    assert elapsed < 3


@pytest.mark.asyncio
async def test_a_silent_rcp_times_out() -> None:
    """wsbrd runs but never reaches D-Bus: only the time limit catches it."""
    result, elapsed = await _check(lambda _t: _Moment(size=None))
    assert result.outcome == "no_dbus"
    assert CHECK_TIMEOUT_S <= elapsed <= CHECK_TIMEOUT_S + 1


@pytest.mark.asyncio
async def test_the_wrong_size_fails_at_once() -> None:
    result, elapsed = await _check(lambda t: _Moment(size="MEDIUM" if t >= 1 else None))
    assert result.outcome == "wrong_size"
    assert result.running_size == "MEDIUM"
    assert elapsed < 3


@pytest.mark.asyncio
async def test_an_outside_restart_starts_the_wait_over() -> None:
    """Restarted from outside at 3 s: the API start resets the count, StartedAt moves."""

    def script(t: float) -> _Moment:
        if t < 3:
            return _Moment(started_at="2026-10-07T09:00:00Z")
        return _Moment(started_at="2026-10-07T09:00:03Z")

    result, elapsed = await _check(script)
    assert result.ok
    assert elapsed >= 3 + STABLE_FOR_S


@pytest.mark.asyncio
async def test_a_radio_restarted_over_and_over_never_passes() -> None:
    """StartedAt moves every 2 s: never stable for 5 s, so the limit ends it."""
    result, _ = await _check(lambda t: _Moment(started_at=f"2026-10-07T09:00:{int(t // 2) * 2:02d}Z"))
    assert not result.ok
    assert result.outcome == "crash_loop"


@pytest.mark.asyncio
async def test_a_proxy_hiccup_is_not_a_verdict() -> None:
    result, _ = await _check(lambda t: _Moment(readable=not 1 <= t < 3))
    assert result.ok


@pytest.mark.asyncio
async def test_a_container_it_can_never_read_times_out_as_unreadable() -> None:
    result, _ = await _check(lambda _t: _Moment(readable=False))
    assert result.outcome == "unreadable"


@pytest.mark.asyncio
async def test_a_size_is_compared_by_wsbrds_name_for_it() -> None:
    result, _ = await _check(lambda _t: _Moment(size="large"), size="LARGE")
    assert result.ok
