# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the read-path meter.

The meter is how the gateway proves, by count rather than by stopwatch, that a
polled route did no per-device work. Two properties carry that proof: the
process-wide totals add up, and a scope sees exactly the work done inside it --
including by the tasks it starts -- and none of the work a loop that was
already running does at the same moment.
"""

from __future__ import annotations

import asyncio
import threading

import pytest

from src.core.shared import read_path_meter
from src.core.shared.read_path_meter import (
    PER_DEVICE_WORK,
    STATE_RESOLVE,
    SUMMARY_BUILD,
    VM_BUILD,
    ReadPathMeter,
    aggregate_hit,
    aggregate_miss,
    per_device_work,
    per_device_work_kinds,
    register_per_device_work,
)

pytestmark = pytest.mark.unit


def test_counts_accumulate_and_snapshot_is_a_copy() -> None:
    meter = ReadPathMeter()
    meter.count(VM_BUILD)
    meter.count(VM_BUILD, 4)

    snap = meter.snapshot()
    snap[VM_BUILD] = 0

    assert meter.snapshot() == {VM_BUILD: 5}


def test_reset_zeroes_every_counter() -> None:
    meter = ReadPathMeter()
    meter.count(SUMMARY_BUILD)
    meter.reset()
    assert meter.snapshot() == {}


def test_a_scope_sees_only_the_counts_made_inside_it() -> None:
    meter = ReadPathMeter()
    meter.count(VM_BUILD)
    with meter.scope() as inside:
        meter.count(VM_BUILD, 2)
    meter.count(VM_BUILD)

    assert inside == {VM_BUILD: 2}
    assert meter.snapshot() == {VM_BUILD: 4}


def test_nested_scopes_keep_the_inner_work_to_the_inner_scope() -> None:
    meter = ReadPathMeter()
    with meter.scope() as outer:
        meter.count(VM_BUILD)
        with meter.scope() as inner:
            meter.count(STATE_RESOLVE)
        meter.count(VM_BUILD)

    assert inner == {STATE_RESOLVE: 1}
    assert outer == {VM_BUILD: 2}


async def test_a_task_started_inside_a_scope_counts_into_it() -> None:
    """A request handler may hand work to a child task; that work is the request's."""
    meter = ReadPathMeter()

    async def child() -> None:
        meter.count(VM_BUILD)

    with meter.scope() as counts:
        await asyncio.create_task(child())

    assert counts == {VM_BUILD: 1}


async def test_a_loop_started_before_the_scope_does_not_count_into_it() -> None:
    """A background loop rebuilding view models mid-request is not the request's work.

    Under the test clock every background loop spins, so without this a read
    would be charged for whatever the freshness sweep happened to do while the
    request was in flight.
    """
    meter = ReadPathMeter()
    go = asyncio.Event()
    done = asyncio.Event()

    async def background() -> None:
        await go.wait()
        meter.count(VM_BUILD, 7)
        done.set()

    task = asyncio.create_task(background())
    with meter.scope() as counts:
        go.set()
        await done.wait()
    await task

    assert counts == {}
    assert meter.snapshot() == {VM_BUILD: 7}


def test_a_thread_given_the_scope_context_counts_into_it() -> None:
    """Sync route handlers run on a worker thread started with a copy of the context."""
    import contextvars

    meter = ReadPathMeter()
    with meter.scope() as counts:
        ctx = contextvars.copy_context()
        worker = threading.Thread(target=ctx.run, args=(meter.count, SUMMARY_BUILD))
        worker.start()
        worker.join()

    assert counts == {SUMMARY_BUILD: 1}


def test_per_device_work_sums_the_per_device_counters_only() -> None:
    counts = {kind: 1 for kind in PER_DEVICE_WORK}
    counts[aggregate_miss("kpi")] = 5
    counts[aggregate_hit("kpi")] = 9

    assert per_device_work(counts) == len(PER_DEVICE_WORK)


def test_a_pack_counter_joins_the_per_device_sum(monkeypatch: pytest.MonkeyPatch) -> None:
    """A pack's per-device counter counts once registered, and only once."""
    monkeypatch.setattr(read_path_meter, "_pack_per_device_work", [])

    assert register_per_device_work("widget_extract") == "widget_extract"
    register_per_device_work("widget_extract")
    register_per_device_work(VM_BUILD)

    assert per_device_work_kinds() == (*PER_DEVICE_WORK, "widget_extract")
    assert per_device_work({VM_BUILD: 2, "widget_extract": 3, "other": 7}) == 5
