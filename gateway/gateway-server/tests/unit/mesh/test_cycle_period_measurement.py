# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The poll loop measures how long its own cycles take and publishes it.

Each mesh's loop is `sleep(interval); poll_mesh_once(sweep)`, so the period a node actually
experiences is the configured interval plus however long the sweep takes. On a
large mesh the sweep dominates -- 20s configured against ~37s of sweep, say --
so the loop reads back the cycle timings it records.

`mean_recent_cycle_period` is pure and gets the arithmetic coverage; the loop
tests cover publication and the concurrency hazards around it.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.devices.connectivity import NodeConnectivity
from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import (
    BOOTSTRAP_SEC_PER_NODE,
    DEFAULT_MESH_ID,
    MeshSweep,
    mean_recent_cycle_period,
    measured_recent_cycle_period,
)

pytestmark = pytest.mark.unit


def _gateway() -> MeshGateway:
    return MeshGateway(rpc=MagicMock(), udp_rpc=MagicMock(), node_stuck_monitor=MagicMock())


def _sweep(gw: MeshGateway) -> MeshSweep:
    return gw.sweeps[DEFAULT_MESH_ID]


def _real_twin(mac: str):
    """A twin whose schedule is a real NodeConnectivity, not a mock.

    The point of the assertion is what next_poll_at derives, so stubbing the
    stamp would test only that a method was called.
    """
    conn = NodeConnectivity(mac=mac)
    conn.apply_poll_schedule(
        max_failed_polls=3,
        poll_interval_sec=20,
        offline_retry_interval_sec=30,
    )
    twin = MagicMock()
    twin.mac = mac
    twin.mesh_id = DEFAULT_MESH_ID
    twin.stamp_cycle_period = conn.stamp_cycle_period
    twin.connectivity = conn
    return twin


# --- the arithmetic -----------------------------------------------------------


def test_a_full_window_averages_the_last_three_periods() -> None:
    # Four completions -> three periods: 57, 57, 60.
    assert mean_recent_cycle_period([0.0, 57.0, 114.0, 174.0], 100) == pytest.approx(58.0)


def test_the_window_slides_past_older_cycles() -> None:
    """An early outlier must not weigh on the estimate forever.

    This is why the spec is a sliding window and not a lifetime average: the
    first cycles of a gateway's life are the least representative it will have.
    """
    stamps = [0.0, 500.0, 557.0, 614.0, 671.0]  # a 500s outlier, then three 57s
    assert mean_recent_cycle_period(stamps, 100) == pytest.approx(57.0)


def test_the_measured_period_is_none_below_a_full_window() -> None:
    """What the dashboard shows as the poll cycle: measured, never estimated."""
    assert measured_recent_cycle_period([0.0, 57.0, 114.0, 174.0]) == pytest.approx(58.0)
    assert measured_recent_cycle_period([0.0, 57.0]) is None


def test_below_a_full_window_the_fleet_size_estimates_it() -> None:
    assert mean_recent_cycle_period([0.0, 57.0], 100) == pytest.approx(100 * BOOTSTRAP_SEC_PER_NODE)


def test_no_history_at_all_still_estimates_from_fleet_size() -> None:
    assert mean_recent_cycle_period([], 40) == pytest.approx(40 * BOOTSTRAP_SEC_PER_NODE)


def test_nothing_to_go_on_yields_no_estimate() -> None:
    """No cycles and no nodes: say nothing rather than zero.

    Zero would be worse than silence -- it targets the past, and the caller has
    a configured-cadence fallback that is at least a real number.
    """
    assert mean_recent_cycle_period([], 0) is None


def test_a_backwards_clock_step_is_dropped_not_averaged() -> None:
    """The timestamps are wall clock, so NTP can step them backwards.

    Averaging a negative gap would drag the estimate below the real period and,
    with enough of them, below zero.
    """
    stamps = [0.0, 57.0, 114.0, 60.0, 117.0, 174.0, 231.0]
    result = mean_recent_cycle_period(stamps, 100)
    assert result is not None
    assert result > 0
    assert result == pytest.approx(57.0)


def test_a_repeated_timestamp_is_skipped_without_costing_the_window() -> None:
    """A duplicate stamp is not a cycle, but the cycles around it still are.

    Dropping the zero gap and averaging the three real periods beats falling
    back to the fleet-size estimate -- the measurements either side of the
    duplicate are as good as any others.
    """
    stamps = [0.0, 57.0, 57.0, 114.0, 171.0]
    assert mean_recent_cycle_period(stamps, 100) == pytest.approx(57.0)


# --- publication --------------------------------------------------------------


def test_the_period_reaches_every_node_on_the_mesh() -> None:
    gw = _gateway()
    for i in range(3):
        mac = f"AA:BB:CC:DD:EE:0{i}"
        gw.registered_nodes[mac] = _real_twin(mac)
    for ts in (0.0, 57.0, 114.0, 171.0):
        _sweep(gw).poll_cycle_history.append({"ts": ts})

    gw._stamp_cycle_period(_sweep(gw))

    for twin in gw.registered_nodes.values():
        assert twin.connectivity.measured_cycle_period_sec == pytest.approx(57.0)


def test_the_mesh_measures_from_its_own_cycle_history() -> None:
    gw = _gateway()
    for ts in (0.0, 57.0, 114.0, 171.0):
        _sweep(gw).poll_cycle_history.append({"ts": ts})
    assert _sweep(gw).measured_cycle_period(0) == pytest.approx(57.0)


def test_only_the_tail_of_a_long_history_is_read() -> None:
    """The ring holds a day of cycles; the estimate wants four entries."""
    gw = _gateway()
    for i in range(500):
        _sweep(gw).poll_cycle_history.append({"ts": float(i * 20)})
    for ts in (10_000.0, 10_057.0, 10_114.0, 10_171.0):
        _sweep(gw).poll_cycle_history.append({"ts": ts})
    assert _sweep(gw).measured_cycle_period(0) == pytest.approx(57.0)


def test_stamping_an_empty_mesh_is_a_no_op() -> None:
    gw = _gateway()
    gw._stamp_cycle_period(_sweep(gw))  # must not raise
    assert gw.registered_nodes == {}


def test_stamp_iterates_a_snapshot_so_registration_during_it_is_safe() -> None:
    """Registration is concurrent with polling; mutating mid-iteration would raise."""
    gw = _gateway()
    mac = "AA:BB:CC:DD:EE:01"
    late = _real_twin("AA:BB:CC:DD:EE:02")

    twin = MagicMock()
    twin.mac = mac
    twin.mesh_id = DEFAULT_MESH_ID

    def _stamp_and_register(_period: float | None) -> None:
        gw.registered_nodes[late.mac] = late

    twin.stamp_cycle_period = _stamp_and_register
    gw.registered_nodes[mac] = twin

    gw._stamp_cycle_period(_sweep(gw))  # must not raise RuntimeError

    assert late.mac in gw.registered_nodes


@pytest.mark.asyncio
async def test_the_loop_publishes_before_it_sleeps() -> None:
    """The period must be readable during the cycle it describes.

    Publishing after the sleep would leave every reader a cycle behind, which
    on a slow mesh is the better part of a minute.
    """
    gw = _gateway()
    mac = "AA:BB:CC:DD:EE:01"
    gw.registered_nodes[mac] = _real_twin(mac)
    _sweep(gw).update_tuning({"polling_interval": 20})
    for ts in (0.0, 57.0, 114.0, 171.0):
        _sweep(gw).poll_cycle_history.append({"ts": ts})

    published_before_sleep: list[float | None] = []

    class _LoopBreakError(Exception):
        """Escapes the infinite loop once the first iteration has been observed."""

    async def _capture_sleep(_seconds: float) -> None:
        published_before_sleep.append(gw.registered_nodes[mac].connectivity.measured_cycle_period_sec)
        raise _LoopBreakError

    gw.poll_mesh_once = AsyncMock()

    import src.mesh.gateway as gateway_module

    original_sleep = gateway_module.sleep
    gateway_module.sleep = _capture_sleep
    try:
        with pytest.raises(_LoopBreakError):
            await gw.poll_nodes_periodically()
    finally:
        gateway_module.sleep = original_sleep

    assert published_before_sleep == [pytest.approx(57.0)]
