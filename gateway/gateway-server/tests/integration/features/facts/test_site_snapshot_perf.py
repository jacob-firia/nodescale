# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The site snapshot stays fast and small on a 200-node site.

Budgets: after one warm-up read, the 95th percentile of 50 sequential reads is
under 500 ms, a response is under 2 MB, and a read is no slower than the per-node
reads it replaces (each node's values, checklist and active alarms). The last holds
on any machine;
the first two are for a development machine at rest, so the test carries the
``perf`` marker and runs only on request (``pytest -m perf -s``), never in the
default run or the CI run. It prints the measured numbers for the record.
"""

from __future__ import annotations

import statistics
import time
from typing import TYPE_CHECKING

import pytest

from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = [pytest.mark.integration, pytest.mark.asyncio, pytest.mark.perf]

NODES = 200
READS = 50
P95_BUDGET_S = 0.5
BODY_BUDGET_BYTES = 2 * 1024 * 1024


@pytest.fixture
async def scale_harness() -> AsyncIterator[E2EHarness]:
    import src.composition.demo

    NodeFactory.compose(packs=[])
    try:
        harness = E2EHarness(use_test_clock=True, scenario="demo_scale", app_factory=src.composition.demo.create_app)
        await harness.start()
        try:
            yield harness
        finally:
            await harness.shutdown()
    finally:
        NodeFactory.reset_templates()


async def test_site_snapshot_perf(scale_harness: E2EHarness) -> None:
    harness = scale_harness
    await harness.advertise()
    for _ in range(2):
        await harness.poll()

    warm = await harness.client.get("/api/v1/facts/snapshot")
    assert warm.status_code == 200, warm.text
    nodes = warm.json()["data"]["nodes"]
    assert len(nodes) == NODES

    timings = []
    size = 0
    for _ in range(READS):
        start = time.perf_counter()
        resp = await harness.client.get("/api/v1/facts/snapshot")
        timings.append(time.perf_counter() - start)
        assert resp.status_code == 200
        size = max(size, len(resp.content))
    p95 = statistics.quantiles(timings, n=20)[-1]

    start = time.perf_counter()
    for node in nodes:
        wp = node["nodeId"]
        for path in (
            f"/api/v1/nodes/{wp}/advanced/values",
            f"/api/v1/commissioning/{wp}/checklist",
            f"/api/v1/alarms?nodeId={wp}&status=active&pageSize=100",
        ):
            resp = await harness.client.get(path)
            assert resp.status_code == 200, path
    per_node_total = time.perf_counter() - start

    print(  # noqa: T201 -- the measured numbers are this test's record
        f"\nsite snapshot, {NODES} nodes: p95 {p95 * 1000:.0f} ms, median {statistics.median(timings) * 1000:.0f} ms, "
        f"body {size / 1024:.0f} KiB; the {NODES * 3} per-node reads it replaces {per_node_total * 1000:.0f} ms"
    )
    assert size < BODY_BUDGET_BYTES
    assert statistics.median(timings) <= per_node_total
    assert p95 < P95_BUDGET_S
