# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for judging whether wsbrd came up on a new network name.

A start under a new name fails in ways a start under the old one does not:
storage saved under another name makes wsbrd exit within a second, and
Docker restarts it over and over. And one way it can look failed is not: a
wsbrd that runs and saved the new name, but whose D-Bus never answers, may
already have devices joining, so it must not be undone. Each test plays a
radio whose state is a function of the simulated time since the start.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

import pytest

from src.core.gateway.ports import RadioInspection
from src.core.gateway.use_cases.services.wsbrd_radio_check import (
    NAME_CHECK_TIMEOUT_S,
    NAME_STABLE_FOR_S,
    check_radio_runs_name,
)
from src.core.shared.clock import TestClock, monotonic, reset_clock, set_clock
from src.mesh.border_router.wsbrd_dbus import WisunRunningValues

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from src.core.gateway.use_cases.services.wsbrd_radio_check import NameCheck

pytestmark = pytest.mark.unit

NEW = "Lab-Net-4"


@dataclass
class _Moment:
    status: str = "running"
    restart_count: int = 0
    started_at: str = "2026-10-07T09:00:00Z"
    exit_code: int = 0
    dbus_name: Optional[str] = NEW
    stored: Optional[str] = NEW
    readable: bool = True


@dataclass
class _ScriptedRadio:
    """A wsbrd whose state at each read is ``script(seconds since the start)``."""

    script: Callable[[float], _Moment]
    t0: float = field(default_factory=monotonic)

    def _now(self) -> _Moment:
        return self.script(monotonic() - self.t0)

    async def inspect(self) -> Optional[RadioInspection]:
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
        if moment.status != "running" or moment.dbus_name is None:
            return None
        return WisunRunningValues(network_name=moment.dbus_name, size="MEDIUM")

    async def read_stored(self) -> Optional[str]:
        return self._now().stored


@pytest.fixture(autouse=True)
def clock() -> Iterator[TestClock]:
    test_clock = TestClock(auto_advance_sleep=True)
    set_clock(test_clock)
    yield test_clock
    reset_clock()


async def _check(script: Callable[[float], _Moment]) -> tuple[NameCheck, float]:
    radio = _ScriptedRadio(script)
    result = await check_radio_runs_name(radio, radio.read_running, radio.read_stored, NEW)
    return result, monotonic() - radio.t0


@pytest.mark.asyncio
async def test_a_good_start_passes_after_running_the_name_for_the_stable_window() -> None:
    result, elapsed = await _check(lambda t: _Moment(dbus_name=NEW if t >= 1 else None, stored=NEW if t >= 2 else None))
    assert result.ok
    assert result.outcome == "ready"
    assert result.running_name == NEW
    assert 2 + NAME_STABLE_FOR_S <= elapsed < 2 + NAME_STABLE_FOR_S + 2


@pytest.mark.asyncio
async def test_a_restart_by_docker_fails_at_once() -> None:
    """Storage saved under another name: wsbrd exits and Docker brings it back."""
    result, elapsed = await _check(
        lambda t: _Moment(dbus_name=None, stored="Lab-Net-3", restart_count=1 if t >= 2 else 0)
    )
    assert result.outcome == "crash_loop"
    assert not result.ok
    assert elapsed < 4


@pytest.mark.asyncio
async def test_restarting_fails_at_once() -> None:
    result, _ = await _check(lambda t: _Moment(status="restarting", dbus_name=None, exit_code=1))
    assert result.outcome == "crash_loop"
    assert result.exit_code == 1


@pytest.mark.asyncio
async def test_a_crash_after_the_name_showed_fails_at_once() -> None:
    result, elapsed = await _check(lambda t: _Moment(restart_count=1 if t >= 10 else 0))
    assert result.outcome == "crash_loop"
    assert 10 <= elapsed < 12


@pytest.mark.asyncio
async def test_exited_fails_at_once() -> None:
    result, _ = await _check(lambda t: _Moment(status="exited", dbus_name=None, exit_code=1))
    assert result.outcome == "exited"
    assert result.exit_code == 1


@pytest.mark.asyncio
async def test_another_name_on_dbus_fails_at_once() -> None:
    result, _ = await _check(lambda t: _Moment(dbus_name="Lab-Net-3"))
    assert result.outcome == "wrong_name"
    assert result.running_name == "Lab-Net-3"


@pytest.mark.asyncio
async def test_dbus_silent_but_stable_with_the_name_saved_is_unconfirmed_not_failed() -> None:
    result, elapsed = await _check(lambda t: _Moment(dbus_name=None))
    assert result.outcome == "unconfirmed"
    assert result.runs_name
    assert not result.ok
    assert NAME_CHECK_TIMEOUT_S <= elapsed < NAME_CHECK_TIMEOUT_S + 2


@pytest.mark.asyncio
async def test_dbus_silent_with_no_name_saved_fails_at_the_limit() -> None:
    """Before br-info is written wsbrd has not passed its name check."""
    result, _ = await _check(lambda t: _Moment(dbus_name=None, stored=None))
    assert result.outcome == "no_dbus"
    assert not result.runs_name


@pytest.mark.asyncio
async def test_a_name_that_shows_late_passes_at_the_limit() -> None:
    """The limit bounds the whole check; a name held without a restart until then is a pass."""
    result, elapsed = await _check(lambda t: _Moment(dbus_name=NEW if t >= 80 else None))
    assert result.outcome == "ready"
    assert NAME_CHECK_TIMEOUT_S <= elapsed < NAME_CHECK_TIMEOUT_S + 2


@pytest.mark.asyncio
async def test_a_start_from_outside_restarts_the_stable_window() -> None:
    result, elapsed = await _check(
        lambda t: _Moment(started_at="2026-10-07T09:00:00Z" if t < 20 else "2026-10-07T09:00:20Z")
    )
    assert result.ok
    assert 20 + NAME_STABLE_FOR_S <= elapsed < 20 + NAME_STABLE_FOR_S + 2


@pytest.mark.asyncio
async def test_an_unreadable_container_throughout_is_its_own_outcome() -> None:
    result, _ = await _check(lambda t: _Moment(readable=False))
    assert result.outcome == "unreadable"


@pytest.mark.asyncio
async def test_a_container_that_never_runs_fails_at_the_limit() -> None:
    result, _ = await _check(lambda t: _Moment(status="created", dbus_name=None, stored=None))
    assert result.outcome == "not_running"
