# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway as its Thread network's commissioner: the ot-ctl commands it sends, and the joining code kept to one line."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from pydantic import SecretStr

from src.mesh.border_router.contract import CommissionerError
from src.mesh.border_router.openthread import OpenThreadBorderRouterAdapter
from src.mesh.border_router.ot_commissioner import OtJoinerCommissioner
from src.mesh.border_router.ot_ctl import OtCtlClient
from tests.unit.mesh.border_router.commissioner_fake import FakeCommissionerDaemon

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

pytestmark = pytest.mark.unit

EUI64 = "18b4300000000002"
CODE = "J01NME"


async def _no_sleep(_: float) -> None:
    return None


_made: list[OtJoinerCommissioner] = []


@pytest.fixture(autouse=True)
async def _close_commissioners() -> AsyncIterator[None]:
    """Each test's commissioners stop their watch when it ends."""
    yield
    while _made:
        await _made.pop().close()


def _commissioner(daemon: FakeCommissionerDaemon, **kwargs: object) -> OtJoinerCommissioner:
    commissioner = OtJoinerCommissioner(daemon.client(), sleep=_no_sleep, **kwargs)  # type: ignore[arg-type]
    _made.append(commissioner)
    return commissioner


async def test_a_disabled_commissioner_is_started_then_the_joiner_added() -> None:
    daemon = FakeCommissionerDaemon(petition_reads=2)
    await _commissioner(daemon).add_joiner(EUI64, SecretStr(CODE), 600)
    assert daemon.sent == [
        "commissioner state",
        "commissioner start",
        "commissioner state",
        "commissioner state",
        "commissioner state",
        f"commissioner joiner add {EUI64} {CODE} 600",
    ]
    assert daemon.joiners == {EUI64: (CODE, 600)}


async def test_an_active_commissioner_is_not_started_again() -> None:
    daemon = FakeCommissionerDaemon(state="active")
    await _commissioner(daemon).add_joiner(EUI64, SecretStr(CODE), 30)
    assert daemon.sent == ["commissioner state", f"commissioner joiner add {EUI64} {CODE} 30"]


async def test_a_petitioning_commissioner_is_waited_for() -> None:
    daemon = FakeCommissionerDaemon(state="petitioning", petition_reads=1)
    await _commissioner(daemon).add_joiner(EUI64, SecretStr(CODE), 600)
    assert "commissioner start" not in daemon.sent
    assert daemon.joiners == {EUI64: (CODE, 600)}


async def test_a_petition_the_leader_never_accepts_is_refused_in_time() -> None:
    daemon = FakeCommissionerDaemon(petition_reads=10_000)
    ticks = iter(range(1000))
    commissioner = _commissioner(daemon, start_timeout_s=5.0, monotonic=lambda: float(next(ticks)))
    with pytest.raises(CommissionerError) as raised:
        await commissioner.add_joiner(EUI64, SecretStr(CODE), 600)
    assert raised.value.reason == "unavailable"
    assert daemon.joiners == {}


async def test_a_gateway_on_no_network_cannot_commission() -> None:
    daemon = FakeCommissionerDaemon(attached=False)
    with pytest.raises(CommissionerError) as raised:
        await _commissioner(daemon).add_joiner(EUI64, SecretStr(CODE), 600)
    assert raised.value.reason == "not_ready"


async def test_a_daemon_built_without_a_commissioner_says_so() -> None:
    daemon = FakeCommissionerDaemon(has_commissioner=False)
    with pytest.raises(CommissionerError) as raised:
        await _commissioner(daemon).add_joiner(EUI64, SecretStr(CODE), 600)
    assert raised.value.reason == "unsupported"
    assert await _commissioner(daemon).state() == "unsupported"
    with pytest.raises(CommissionerError) as raised:
        await _commissioner(daemon).remove_joiner(EUI64)
    assert raised.value.reason == "unsupported"


async def test_a_full_joiner_table_is_refused_without_the_code() -> None:
    daemon = FakeCommissionerDaemon(state="active", capacity=0)
    with pytest.raises(CommissionerError) as raised:
        await _commissioner(daemon).add_joiner(EUI64, SecretStr(CODE), 600)
    assert raised.value.reason == "full"
    assert CODE not in str(raised.value)


async def test_a_radio_that_does_not_answer_is_unavailable() -> None:
    def refuse() -> object:
        raise ConnectionRefusedError("no daemon")

    commissioner = OtJoinerCommissioner(OtCtlClient("x", connect=refuse), sleep=_no_sleep)  # type: ignore[arg-type]
    with pytest.raises(CommissionerError) as raised:
        await commissioner.add_joiner(EUI64, SecretStr(CODE), 600)
    assert raised.value.reason == "unavailable"
    assert await commissioner.state() == "unavailable"


async def test_the_code_is_in_no_log_line_and_no_error(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("DEBUG")
    daemon = FakeCommissionerDaemon(petition_reads=0)
    daemon.unsolicited.append("Commissioner: Joiner start 2a3b4c5d6e7f8091")
    commissioner = _commissioner(daemon)
    await commissioner.add_joiner(EUI64, SecretStr(CODE), 600)
    daemon.state = "disabled"
    with pytest.raises(CommissionerError) as raised:
        daemon.start_error = "Error 1: Failed"
        await commissioner.add_joiner(EUI64, SecretStr(CODE), 600)
    assert "Joiner start 2a3b4c5d6e7f8091" in caplog.text
    assert CODE not in caplog.text
    assert CODE not in str(raised.value)


async def test_remove_sends_the_remove_and_tolerates_an_entry_already_gone() -> None:
    daemon = FakeCommissionerDaemon(state="active", joiners={EUI64: (CODE, 600)})
    commissioner = _commissioner(daemon)
    await commissioner.remove_joiner(EUI64)
    await commissioner.remove_joiner(EUI64)
    daemon.state = "disabled"
    await commissioner.remove_joiner(EUI64)
    assert daemon.sent == [f"commissioner joiner remove {EUI64}"] * 3
    assert daemon.joiners == {}


async def test_state_reads_the_commissioner_state() -> None:
    daemon = FakeCommissionerDaemon(state="active")
    assert await _commissioner(daemon).state() == "active"
    assert daemon.sent == ["commissioner state"]


def test_the_openthread_adapter_offers_its_commissioner() -> None:
    adapter = OpenThreadBorderRouterAdapter(ctl=FakeCommissionerDaemon().client())
    assert isinstance(adapter.joiner_commissioner, OtJoinerCommissioner)


class _TakenSession:
    """A session another ot-ctl client takes ``taken`` times: closed before any answer, as ot-daemon does."""

    def __init__(self, daemon: FakeCommissionerDaemon, taken: int) -> None:
        self.taken = taken
        self._inner = daemon.client()

    def client(self) -> OtCtlClient:
        def connect() -> object:
            session = self._inner._connect()
            if self.taken > 0:
                self.taken -= 1
                session.recv = lambda _n: b""  # type: ignore[attr-defined]
            return session

        return OtCtlClient("/run/openthread/test.sock", connect=connect)  # type: ignore[arg-type]


async def test_a_session_another_client_holds_is_tried_again_before_the_radio_counts_as_silent() -> None:
    daemon = FakeCommissionerDaemon(state="active")
    # Each command's own client opens a second session before it gives up: 4 taken is 2 failed sends.
    commissioner = OtJoinerCommissioner(_TakenSession(daemon, taken=4).client(), sleep=_no_sleep)
    _made.append(commissioner)
    await commissioner.add_joiner(EUI64, SecretStr(CODE), 600)
    assert daemon.joiners == {EUI64: (CODE, 600)}


async def test_a_session_taken_for_good_is_unavailable() -> None:
    daemon = FakeCommissionerDaemon(state="active")
    commissioner = OtJoinerCommissioner(_TakenSession(daemon, taken=1000).client(), sleep=_no_sleep)
    with pytest.raises(CommissionerError) as raised:
        await commissioner.add_joiner(EUI64, SecretStr(CODE), 600)
    assert raised.value.reason == "unavailable"


class _Ticker:
    """The watch's sleep: each ``tick`` lets it make one check, and returns once that check is done."""

    def __init__(self) -> None:
        self._go: asyncio.Queue[None] = asyncio.Queue()
        self.sleeps = 0

    async def sleep(self, _: float) -> None:
        self.sleeps += 1
        await self._go.get()

    async def _until(self, done: Callable[[], bool]) -> None:
        for _ in range(500):
            if done():
                return
            await asyncio.sleep(0.01)
        raise AssertionError("the watch made no check")

    async def tick(self, commissioner: OtJoinerCommissioner) -> None:
        watch = commissioner._watch_task
        assert watch is not None
        await self._until(lambda: self.sleeps > 0)  # waiting for its first check
        before = self.sleeps
        self._go.put_nowait(None)
        await self._until(lambda: self.sleeps > before or watch.done())


def _watched(daemon: FakeCommissionerDaemon, clock: list[float]) -> tuple[OtJoinerCommissioner, _Ticker]:
    ticker = _Ticker()
    commissioner = _commissioner(daemon, monotonic=lambda: clock[0], watch_sleep=ticker.sleep)
    return commissioner, ticker


def _leader_drops_it(daemon: FakeCommissionerDaemon) -> None:
    """A missed keep-alive: the daemon stops the commissioner and clears its joiners."""
    daemon.state, daemon.petition_reads = "disabled", 0
    daemon.joiners.clear()


async def test_a_commissioner_that_stops_with_a_node_pending_is_started_again_and_the_node_added_back() -> None:
    clock = [1000.0]
    daemon = FakeCommissionerDaemon(state="active")
    commissioner, ticker = _watched(daemon, clock)
    await commissioner.add_joiner(EUI64, SecretStr(CODE), 600)
    clock[0] += 100
    _leader_drops_it(daemon)
    await ticker.tick(commissioner)
    assert daemon.state == "active"
    assert daemon.joiners == {EUI64: (CODE, 500)}


async def test_an_add_that_finds_it_stopped_puts_the_other_pending_nodes_back() -> None:
    clock = [1000.0]
    daemon = FakeCommissionerDaemon(state="active")
    commissioner, _ = _watched(daemon, clock)
    await commissioner.add_joiner(EUI64, SecretStr(CODE), 600)
    clock[0] += 100
    _leader_drops_it(daemon)
    await commissioner.add_joiner("18b4300000000003", SecretStr("OTHER1"), 60)
    assert daemon.joiners == {EUI64: (CODE, 500), "18b4300000000003": ("OTHER1", 60)}


async def test_a_removed_joined_or_expired_node_is_not_added_back_and_the_watch_ends() -> None:
    clock = [1000.0]
    daemon = FakeCommissionerDaemon(state="active")
    commissioner, ticker = _watched(daemon, clock)
    await commissioner.add_joiner(EUI64, SecretStr(CODE), 600)
    await commissioner.add_joiner("18b4300000000003", SecretStr("OTHER1"), 60)
    await commissioner.add_joiner("18b4300000000004", SecretStr("OTHER2"), 600)
    await commissioner.remove_joiner(EUI64)
    commissioner.forget("18b4300000000004")
    clock[0] += 61
    _leader_drops_it(daemon)
    daemon.sent.clear()
    await ticker.tick(commissioner)
    assert commissioner._watch_task is not None
    assert commissioner._watch_task.done()
    assert daemon.sent == []
    assert daemon.state == "disabled"


async def test_a_remove_the_radio_does_not_answer_keeps_the_node_watched() -> None:
    clock = [1000.0]
    daemon = FakeCommissionerDaemon(state="active")
    commissioner, ticker = _watched(daemon, clock)
    await commissioner.add_joiner(EUI64, SecretStr(CODE), 600)
    original = daemon.answer
    daemon.answer = lambda command: ["Error 1: Failed"] if "remove" in command else original(command)  # type: ignore[method-assign]
    with pytest.raises(CommissionerError):
        await commissioner.remove_joiner(EUI64)
    daemon.answer = original  # type: ignore[method-assign]
    _leader_drops_it(daemon)
    await ticker.tick(commissioner)
    assert daemon.joiners == {EUI64: (CODE, 600)}
