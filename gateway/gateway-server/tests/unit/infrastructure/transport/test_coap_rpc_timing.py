# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the per-node timing in CoAPRPC.send_rpc_with_timeout.

A poll that loses its response (ConRetransmitsExceeded) is not sent again: the
node firmware answers a retransmit from its cached reply, so the transport's
own retransmits recover a lost response, and a failed exchange backs the
node's RTO off for the next one.

These drive the real CoAPRPC.send_rpc_with_timeout with send_rpc stubbed, so
the control flow is exercised without any real network.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock

import aiocoap.error
import pytest

from src.mesh.coap_rpc import THREAD_TIMING, WISUN_TIMING, CoAPRPC, NodeRto, _NodeTuning, _ProbeTuning

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_a_failed_poll_is_not_sent_again() -> None:
    for timing in (WISUN_TIMING, THREAD_TIMING):
        rpc = CoAPRPC(context=None)
        rpc.send_rpc = AsyncMock(side_effect=aiocoap.error.ConRetransmitsExceeded)  # type: ignore[method-assign]

        with pytest.raises(aiocoap.error.ConRetransmitsExceeded):
            await rpc.send_rpc_with_timeout("coap://[::1]:1", "get", [], timeout=5.0, timing=timing)

        assert rpc.send_rpc.await_count == 1


URI = "coap://[::1]:1"


def _measured(rpc: CoAPRPC, rtt: float = 2.0) -> None:
    """Give the node one clean sample, so it has an RTO."""
    rpc._rto.setdefault(URI, NodeRto(WISUN_TIMING)).on_sample(rtt)


@pytest.mark.asyncio
async def test_an_unmeasured_node_is_probed_and_its_answer_seeds_the_rto() -> None:
    rpc = CoAPRPC(context=None)
    rpc.send_rpc = AsyncMock(return_value={})  # type: ignore[method-assign]

    await rpc.send_rpc_with_timeout(URI, "get", [], timeout=5.0, timing=WISUN_TIMING)

    assert isinstance(rpc.send_rpc.call_args.kwargs["transport_tuning"], _ProbeTuning)
    assert rpc._rto[URI].rto == WISUN_TIMING.rto_floor_sec  # a near-instant answer, clamped


@pytest.mark.asyncio
async def test_a_measured_node_is_sent_its_own_rto_with_one_retransmit() -> None:
    rpc = CoAPRPC(context=None)
    _measured(rpc, 2.0)
    rpc.send_rpc = AsyncMock(return_value={})  # type: ignore[method-assign]

    await rpc.send_rpc_with_timeout(URI, "get", [], timeout=5.0, timing=WISUN_TIMING)

    tuning = rpc.send_rpc.call_args.kwargs["transport_tuning"]
    assert isinstance(tuning, _NodeTuning)
    assert tuning.MAX_RETRANSMIT == 1
    assert tuning.ACK_TIMEOUT == 6.0  # first sample R=2: RTO = 3R


@pytest.mark.asyncio
async def test_cmd_uses_the_node_tuning_too() -> None:
    rpc = CoAPRPC(context=None)
    _measured(rpc)
    rpc.send_rpc = AsyncMock(return_value={})  # type: ignore[method-assign]

    await rpc.send_rpc_with_timeout(URI, "cmd", ["x"], timeout=5.0, timing=WISUN_TIMING)

    assert isinstance(rpc.send_rpc.call_args.kwargs["transport_tuning"], _NodeTuning)


@pytest.mark.asyncio
async def test_fget_is_always_a_probe_and_never_sampled() -> None:
    """A 1 KB full read in a restart storm outlasts a get's RTO; retransmitting it doubles the load."""
    rpc = CoAPRPC(context=None)
    _measured(rpc, 2.0)
    rpc.send_rpc = AsyncMock(return_value={})  # type: ignore[method-assign]

    await rpc.send_rpc_with_timeout(URI, "fget", [], timeout=5.0, timing=WISUN_TIMING)

    assert isinstance(rpc.send_rpc.call_args.kwargs["transport_tuning"], _ProbeTuning)
    assert rpc._rto[URI].srtt == 2.0


@pytest.mark.asyncio
async def test_a_probe_sends_one_frame_and_does_not_retry() -> None:
    """An offline node: the long wait, and the caller already retries on its own interval."""
    rpc = CoAPRPC(context=None)
    _measured(rpc)
    rpc.send_rpc = AsyncMock(side_effect=aiocoap.error.ConRetransmitsExceeded)  # type: ignore[method-assign]

    with pytest.raises(aiocoap.error.ConRetransmitsExceeded):
        await rpc.send_rpc_with_timeout(URI, "get", [], timeout=5.0, probe=True, timing=WISUN_TIMING)

    assert rpc.send_rpc.await_count == 1
    assert isinstance(rpc.send_rpc.call_args.kwargs["transport_tuning"], _ProbeTuning)


def test_the_deadline_outlasts_the_transports_own_give_up() -> None:
    """Probe 30-45 s plus slack; a measured node's RTO x 3 x 1.5 plus slack."""
    rpc = CoAPRPC(context=None)
    assert rpc.attempt_timeout(URI, 10, "get", timing=WISUN_TIMING) == 47.0
    assert rpc.attempt_timeout(URI, 60, "get", timing=WISUN_TIMING) == 60
    _measured(rpc, 2.0)
    assert rpc.attempt_timeout(URI, 0.0, "get", timing=WISUN_TIMING) == pytest.approx(6.0 * 4.5 + 2)
    assert rpc.attempt_timeout(URI, 0.0, "fget", timing=WISUN_TIMING) == 47.0
    assert rpc.attempt_timeout(URI, 0.0, "get", probe=True, timing=WISUN_TIMING) == 47.0


@pytest.mark.asyncio
async def test_a_give_up_doubles_the_rto_for_the_next_poll() -> None:
    rpc = CoAPRPC(context=None)
    _measured(rpc, 2.0)
    rpc.send_rpc = AsyncMock(side_effect=[aiocoap.error.ConRetransmitsExceeded, {}])  # type: ignore[method-assign]

    with pytest.raises(aiocoap.error.ConRetransmitsExceeded):
        await rpc.send_rpc_with_timeout(URI, "get", [], timeout=0.0, timing=WISUN_TIMING)
    await rpc.send_rpc_with_timeout(URI, "get", [], timeout=0.0, timing=WISUN_TIMING)

    first, second = (c.kwargs["transport_tuning"].ACK_TIMEOUT for c in rpc.send_rpc.call_args_list)
    assert (first, second) == (6.0, 12.0)


@pytest.mark.asyncio
async def test_a_short_timeout_does_not_cut_an_exchange_short() -> None:
    """A reply that lands inside the CoAP budget is taken, whatever the caller passed."""
    rpc = CoAPRPC(context=None)

    async def _slow(*_a: Any, **_kw: Any) -> dict[str, int]:
        await asyncio.sleep(0.1)
        return {"ok": 1}

    rpc.send_rpc = AsyncMock(side_effect=_slow)  # type: ignore[method-assign]

    assert await rpc.send_rpc_with_timeout(URI, "cmd", ["x"], timeout=0.01, timing=WISUN_TIMING) == {"ok": 1}


def test_rto_follows_rfc_6298() -> None:
    rto = NodeRto(WISUN_TIMING)
    assert rto.rto is None
    rto.on_timeout()  # nothing to back off yet
    assert rto.rto is None
    rto.on_sample(4.0)  # first sample: SRTT = R, RTTVAR = R/2, RTO = 3R
    assert (rto.srtt, rto.rttvar, rto.rto) == (4.0, 2.0, 12.0)
    rto.on_sample(4.0)  # RTTVAR = 3/4 x 2 + 1/4 x 0; SRTT unchanged
    assert rto.rto == pytest.approx(4.0 + 4 * 1.5)


def test_rto_is_clamped_and_backs_off_to_the_ceiling() -> None:
    rto = NodeRto(WISUN_TIMING)
    rto.on_sample(0.1)
    assert rto.rto == WISUN_TIMING.rto_floor_sec
    for _ in range(10):
        rto.on_timeout()
    assert rto.rto == WISUN_TIMING.rto_ceiling_sec


def test_only_an_exchange_that_cannot_have_been_retransmitted_is_sampled() -> None:
    """Karn: a replayed response is indistinguishable from the original."""
    rpc = CoAPRPC(context=None)
    rpc._observe(URI, "get", _NodeTuning(5.0), 6.0, WISUN_TIMING)  # past ACK_TIMEOUT: a retransmit may have fired
    assert rpc._rto[URI].srtt is None
    rpc._observe(URI, "get", _NodeTuning(5.0), 4.0, WISUN_TIMING)
    assert rpc._rto[URI].srtt == 4.0
    rpc._observe(
        URI, "get", _ProbeTuning(WISUN_TIMING), 20.0, WISUN_TIMING
    )  # never retransmits, so always a clean sample
    assert rpc._rto[URI].srtt == pytest.approx(4.0 + (20.0 - 4.0) / 8)


THREAD_URI = "coap://[fdde:ad00:beef::9]:5683"


def test_each_timing_has_its_probe_wait() -> None:
    assert WISUN_TIMING.probe_wait_sec == 45.0
    assert THREAD_TIMING.probe_wait_sec == 12.0


def test_a_thread_node_is_kept_within_threads_bounds() -> None:
    rto = NodeRto(THREAD_TIMING)
    rto.on_sample(0.025)  # a one-hop poll at wpan0
    assert rto.rto == THREAD_TIMING.rto_floor_sec
    for _ in range(10):
        rto.on_timeout()
    assert rto.rto == THREAD_TIMING.rto_ceiling_sec


def test_a_thread_probe_waits_the_thread_probe_wait() -> None:
    rpc = CoAPRPC(context=None)
    assert rpc.attempt_timeout(THREAD_URI, 0.0, "get", timing=THREAD_TIMING) == 14.0
    assert rpc.attempt_timeout(THREAD_URI, 0.0, "fget", timing=THREAD_TIMING) == 14.0


@pytest.mark.asyncio
async def test_a_failed_thread_poll_is_sent_once_at_threads_floor() -> None:
    """Node firmware answers a retransmit from its cached reply (core/coap_server.c)."""
    rpc = CoAPRPC(context=None)
    rpc._rto.setdefault(THREAD_URI, NodeRto(THREAD_TIMING)).on_sample(0.025)
    rpc.send_rpc = AsyncMock(side_effect=aiocoap.error.ConRetransmitsExceeded)  # type: ignore[method-assign]

    with pytest.raises(aiocoap.error.ConRetransmitsExceeded):
        await rpc.send_rpc_with_timeout(THREAD_URI, "get", [], timeout=0.0, timing=THREAD_TIMING)

    assert rpc.send_rpc.await_count == 1
    assert rpc.send_rpc.call_args.kwargs["transport_tuning"].ACK_TIMEOUT == 1.0


async def _three_failed_polls(timing: Any) -> float:
    """The longest the transport waits on three polls of a silent node one hop away."""
    rpc = CoAPRPC(context=None)
    rpc._rto.setdefault(THREAD_URI, NodeRto(timing)).on_sample(0.025)
    budgets: list[float] = []

    async def _silent(*_a: Any, **kw: Any) -> None:
        budgets.append(kw["transport_tuning"].MAX_TRANSMIT_WAIT)
        raise aiocoap.error.ConRetransmitsExceeded

    rpc.send_rpc = AsyncMock(side_effect=_silent)  # type: ignore[method-assign]
    for _ in range(3):
        with pytest.raises(aiocoap.error.ConRetransmitsExceeded):
            await rpc.send_rpc_with_timeout(THREAD_URI, "get", [], timeout=0.0, timing=timing)
    return sum(budgets)


@pytest.mark.asyncio
async def test_a_silent_thread_node_runs_out_of_polls_in_half_a_minute() -> None:
    """On the Wi-SUN timing the same node takes about a minute and a half.

    Each attempt doubles the RTO. Wi-SUN's three polls, at RTOs of 3, 6 and
    12 s, wait at most 94.5 s. Thread's three, at 1, 2 and 4 s, wait at most
    31.5 s.
    """
    assert await _three_failed_polls(THREAD_TIMING) == pytest.approx(4.5 + 9 + 18)
    assert await _three_failed_polls(WISUN_TIMING) == pytest.approx(13.5 + 27 + 54)
