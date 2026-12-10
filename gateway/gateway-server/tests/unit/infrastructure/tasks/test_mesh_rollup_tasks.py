# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The two background loops behind the mesh rollup history.

The property that matters is that neither loop can die. Losing a
minute of RSSI samples costs one window some precision; an escaped exception
costs every window after it, silently, and the gap only becomes visible
when somebody opens the chart looking for the answer to an outage.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from src.infrastructure.tasks.mesh_rollup_tasks import run_rollup_pruner, run_rssi_sampler

pytestmark = pytest.mark.unit


async def _run_briefly(coro: Any, ticks: int = 3) -> None:
    """Let a loop run a few near-zero-interval ticks, then cancel it."""
    task = asyncio.create_task(coro)
    for _ in range(ticks * 4):
        await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


class _CountingAccumulator:
    def __init__(self, *, explode: bool = False) -> None:
        self.calls = 0
        self._explode = explode

    def sample(self, gateway: Any, node_registry: Any) -> int:
        """Counts calls; what it was handed is the sampler's business, not this
        loop's, and is covered by the accumulator's own tests."""
        _ = (gateway, node_registry)
        self.calls += 1
        if self._explode:
            raise RuntimeError("registry mid-swap")
        return 1


class _CountingRepo:
    def __init__(self, *, explode: bool = False, removed: int = 0) -> None:
        self.calls = 0
        self._explode = explode
        self._removed = removed

    def prune(self) -> int:
        self.calls += 1
        if self._explode:
            raise RuntimeError("database is locked")
        return self._removed


class TestTheRssiSampler:
    @pytest.mark.asyncio
    async def test_it_samples_repeatedly(self) -> None:
        acc = _CountingAccumulator()

        await _run_briefly(run_rssi_sampler(acc, lambda: object(), object(), interval_seconds=0))

        assert acc.calls > 1

    @pytest.mark.asyncio
    async def test_a_failing_tick_does_not_end_the_loop(self) -> None:
        acc = _CountingAccumulator(explode=True)

        await _run_briefly(run_rssi_sampler(acc, lambda: object(), object(), interval_seconds=0))

        assert acc.calls > 1  # it kept going after the first raise

    @pytest.mark.asyncio
    async def test_it_asks_for_the_gateway_each_tick(self) -> None:
        """A context reset replaces the gateway object; holding a reference
        would sample a dead one for the rest of the process's life."""
        asked = 0

        def source() -> Any:
            nonlocal asked
            asked += 1
            return object()

        await _run_briefly(run_rssi_sampler(_CountingAccumulator(), source, object(), interval_seconds=0))

        assert asked > 1


class TestThePruner:
    @pytest.mark.asyncio
    async def test_it_prunes_at_startup(self) -> None:
        """A gateway that was off for a fortnight comes back holding a fortnight
        of rows nobody will ever chart."""
        repo = _CountingRepo(removed=500)

        await _run_briefly(run_rollup_pruner(repo, interval_seconds=0), ticks=1)

        assert repo.calls >= 1

    @pytest.mark.asyncio
    async def test_a_failing_prune_does_not_end_the_loop(self) -> None:
        repo = _CountingRepo(explode=True)

        await _run_briefly(run_rollup_pruner(repo, interval_seconds=0))

        assert repo.calls > 1
