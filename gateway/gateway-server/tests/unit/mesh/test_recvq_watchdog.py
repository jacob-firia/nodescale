# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests: CoAP receive-queue watchdog (reader-death detection).

Covers the /proc/net/udp6 sampler, the pure two-sample stall rule, and the
MeshGateway recovery action: an immediate context reset that bypasses the
generic MIN_RESET_INTERVAL debounce but is bounded by the watchdog's own
fire-rate limit.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.shared.clock import epoch
from src.mesh.gateway import MeshGateway
from src.mesh.recvq_watchdog import RecvqGrowthProbe, RecvqStallDetector, read_udp6_recvq_bytes

pytestmark = pytest.mark.unit

# Real /proc/net/udp6 shape: header + one socket on port 5683 (0x1633) with
# rx_queue 0x28140 (=164160, a queue held at the receive buffer's limit) and one on another port.
_PROC_UDP6 = (
    "  sl  local_address                         remote_address                        "
    "st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode ref pointer drops\n"
    " 1633: 00000000000000000000000000000000:1633 "
    "00000000000000000000000000000000:0000 07 00000000:00028140 "
    "00:00000000 00000000  1000        0 12345 2 0000000000000000 21\n"
    " 2113: 00000000000000000000000000000000:0841 "
    "00000000000000000000000000000000:0000 07 00000000:00000000 "
    "00:00000000 00000000  1000        0 12346 2 0000000000000000 0\n"
)


def test_sampler_reads_rx_queue_for_bound_port(tmp_path):
    proc = tmp_path / "udp6"
    proc.write_text(_PROC_UDP6)
    assert read_udp6_recvq_bytes(5683, proc_path=str(proc)) == 0x28140
    assert read_udp6_recvq_bytes(2113, proc_path=str(proc)) == 0


def test_sampler_returns_none_when_no_socket_or_no_proc(tmp_path):
    proc = tmp_path / "udp6"
    proc.write_text(_PROC_UDP6)
    assert read_udp6_recvq_bytes(9999, proc_path=str(proc)) is None
    assert read_udp6_recvq_bytes(5683, proc_path=str(tmp_path / "missing")) is None


def test_sampler_takes_max_across_reuseport_sockets(tmp_path):
    lines = _PROC_UDP6 + (
        " 1633: 00000000000000000000000000000000:1633 "
        "00000000000000000000000000000000:0000 07 00000000:00000010 "
        "00:00000000 00000000  1000        0 12347 2 0000000000000000 0\n"
    )
    proc = tmp_path / "udp6"
    proc.write_text(lines)
    assert read_udp6_recvq_bytes(5683, proc_path=str(proc)) == 0x28140


def test_stall_rule_requires_two_above_threshold_non_shrinking_samples():
    det = RecvqStallDetector()
    threshold = 16384
    assert det.observe(0, threshold) is False
    assert det.observe(20000, threshold) is False  # first above-threshold sample
    assert det.observe(34000, threshold) is True  # sustained, still filling
    assert det.observe(34000, threshold) is True  # pegged flat also counts


def test_stall_rule_clears_on_drain_or_missing_sample():
    det = RecvqStallDetector()
    threshold = 16384
    det.observe(20000, threshold)
    assert det.observe(18000, threshold) is False  # queue shrank => reader alive
    det.observe(20000, threshold)
    assert det.observe(None, threshold) is False  # no evidence clears the window
    assert det.observe(34000, threshold) is False  # window restarts after None


def _gateway() -> MeshGateway:
    rpc = MagicMock()
    rpc.restart_context = AsyncMock()
    gw = MeshGateway(rpc=rpc, udp_rpc=MagicMock())
    return gw


@pytest.mark.asyncio
async def test_stall_fires_immediate_reset_bypassing_debounce():
    """A detected stall resets the context even inside MIN_RESET_INTERVAL."""
    from src.infrastructure.errors.error_store import get_error_store, init_error_store

    init_error_store(capacity=20)
    gw = _gateway()
    gw.last_context_reset = epoch() - 5  # a reset just happened

    await gw._recvq_watchdog_check_once(20000)
    assert gw.context_reset_count == 0  # single sample is not a stall

    await gw._recvq_watchdog_check_once(34000)
    assert gw.context_reset_count == 1
    assert gw._context_reset_trigger == "recvq_stall"
    gw.rpc.restart_context.assert_awaited_once()

    store = get_error_store()
    assert store is not None
    codes = [r["error_code"] for r in store.get_recent(limit=20)]
    assert "coap_recvq_stall" in codes


@pytest.mark.asyncio
async def test_fire_rate_is_bounded_by_min_fire_interval():
    """A reader that stays dead after a reset re-fires only after the cooldown."""
    gw = _gateway()

    await gw._recvq_watchdog_check_once(20000)
    await gw._recvq_watchdog_check_once(34000)
    assert gw.context_reset_count == 1

    # Queue refills immediately (reset did not fix the reader) — still inside
    # the fire cooldown, so no second reset.
    await gw._recvq_watchdog_check_once(20000)
    await gw._recvq_watchdog_check_once(34000)
    assert gw.context_reset_count == 1

    # After the cooldown elapses the watchdog fires again.
    gw._recvq_last_fire_monotonic -= gw.config["recvq_min_fire_interval"] + 1
    await gw._recvq_watchdog_check_once(20000)
    await gw._recvq_watchdog_check_once(34000)
    assert gw.context_reset_count == 2


@pytest.mark.asyncio
async def test_healthy_queue_never_resets():
    gw = _gateway()
    for depth in (0, 1200, 0, 900, 0):
        await gw._recvq_watchdog_check_once(depth)
    assert gw.context_reset_count == 0
    gw.rpc.restart_context.assert_not_awaited()


@pytest.mark.asyncio
async def test_check_skipped_while_reset_in_progress():
    gw = _gateway()
    gw.context_reset_in_progress = True
    await gw._recvq_watchdog_check_once(34000)
    await gw._recvq_watchdog_check_once(50000)
    assert gw.context_reset_count == 0


# ---------------------------------------------------------------------------
# Fast post-ICMP reader check: growth rule + gateway arming semantics
# ---------------------------------------------------------------------------


def test_growth_rule_needs_a_non_empty_queue_that_is_still_climbing():
    probe = RecvqGrowthProbe()
    assert probe.observe(1200) is False  # first sample only seeds the pair
    assert probe.observe(3600) is True  # climbing from a non-empty start


def test_growth_rule_ignores_a_healthy_socket():
    """A live reader empties the queue between samples, so the pair starts at
    zero and the rule cannot fire — which is what keeps the check from
    resetting the context every time a node reboots normally."""
    probe = RecvqGrowthProbe()
    probe.observe(0)
    assert probe.observe(4000) is False  # burst arriving, but from empty
    probe.arm()
    probe.observe(4000)
    assert probe.observe(4000) is False  # flat is not growth
    probe.arm()
    probe.observe(4000)
    assert probe.observe(1200) is False  # draining


def test_growth_rule_treats_a_missing_sample_as_no_evidence():
    probe = RecvqGrowthProbe()
    probe.observe(1200)
    assert probe.observe(None) is False
    assert probe.observe(3600) is False  # the None restarted the pair


@pytest.mark.asyncio
async def test_fast_check_resets_on_growth_with_no_traffic():
    """A dead reader's signature, ten seconds in: queue climbing, fleet silent.

    The absolute stall threshold (16 KB) is still a minute away at this point
    — that is the whole reason this check exists.
    """
    from src.infrastructure.errors.error_store import get_error_store, init_error_store

    init_error_store(capacity=20)
    gw = _gateway()
    gw._config["recvq_fast_check_delay"] = 0
    gw._config["recvq_fast_check_spacing"] = 0
    depths = iter([1200, 3600])
    gw._recvq_read_fn = lambda: next(depths)

    gw._arm_fast_recvq_check("AA:BB:CC:DD:EE:01")
    await gw._recvq_fast_task

    assert gw.context_reset_count == 1
    assert gw._context_reset_trigger == "recvq_growth"
    store = get_error_store()
    assert store is not None
    assert "coap_recvq_growth" in [r["error_code"] for r in store.get_recent(limit=20)]


@pytest.mark.asyncio
async def test_fast_check_stands_down_when_a_node_answered():
    """Growth alone is just load. A node answering since the errno proves the
    reader is alive, and this check must defer to that."""
    gw = _gateway()
    gw._config["recvq_fast_check_delay"] = 0
    gw._config["recvq_fast_check_spacing"] = 0
    depths = iter([1200, 3600])
    gw._recvq_read_fn = lambda: next(depths)

    gw._arm_fast_recvq_check("AA:BB:CC:DD:EE:01")
    gw._last_any_node_success_monotonic += 1  # a poll succeeded meanwhile
    await gw._recvq_fast_task

    assert gw.context_reset_count == 0


@pytest.mark.asyncio
async def test_fast_check_stands_down_when_the_queue_is_not_growing():
    gw = _gateway()
    gw._config["recvq_fast_check_delay"] = 0
    gw._config["recvq_fast_check_spacing"] = 0
    depths = iter([0, 0])
    gw._recvq_read_fn = lambda: next(depths)

    gw._arm_fast_recvq_check("AA:BB:CC:DD:EE:01")
    await gw._recvq_fast_task

    assert gw.context_reset_count == 0


@pytest.mark.asyncio
async def test_fast_check_is_one_shot_across_a_burst_of_errnos():
    """A reader death makes every node error at once. Twenty probes would all
    ask the same question about the same socket."""
    gw = _gateway()
    gw._config["recvq_fast_check_delay"] = 0
    gw._config["recvq_fast_check_spacing"] = 0
    gw._recvq_read_fn = lambda: 0

    gw._arm_fast_recvq_check("AA:BB:CC:DD:EE:01")
    first = gw._recvq_fast_task
    gw._arm_fast_recvq_check("AA:BB:CC:DD:EE:02")
    assert gw._recvq_fast_task is first

    await first
    # Once it has run, a later errno may arm a fresh probe.
    gw._arm_fast_recvq_check("AA:BB:CC:DD:EE:03")
    assert gw._recvq_fast_task is not first
    await gw._recvq_fast_task


@pytest.mark.asyncio
async def test_fast_check_survives_a_sampler_that_raises():
    """A diagnostic must never be able to break the poll loop that armed it."""
    gw = _gateway()
    gw._config["recvq_fast_check_delay"] = 0
    gw._config["recvq_fast_check_spacing"] = 0

    def boom() -> int:
        raise OSError("proc unreadable")

    gw._recvq_read_fn = boom

    gw._arm_fast_recvq_check("AA:BB:CC:DD:EE:01")
    await gw._recvq_fast_task  # must not raise

    assert gw.context_reset_count == 0


def test_cancel_pending_probes_is_safe_with_nothing_in_flight():
    gw = _gateway()
    gw.cancel_pending_probes()
    assert gw._recvq_fast_task is None


def test_reader_stalled_reports_only_on_evidence():
    gw = _gateway()
    threshold = gw.config["recvq_stall_threshold_bytes"]

    gw._recvq_read_fn = lambda: None
    assert gw.coap_reader_stalled() is False, "no sampler must never claim a stall"

    gw._recvq_read_fn = lambda: 0
    assert gw.coap_reader_stalled() is False

    gw._recvq_read_fn = lambda: threshold
    assert gw.coap_reader_stalled() is True
