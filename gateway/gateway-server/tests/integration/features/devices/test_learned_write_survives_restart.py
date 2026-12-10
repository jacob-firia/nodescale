# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A write to a learned set that is still pending when the gateway restarts is sent once the node answers.

A learned set is not in the compiled data model, and after a restart the
gateway does not know which bundle a node runs until the node answers again.
The restart restore therefore cannot rebuild a learned row at boot; it rebuilds
it on the first poll that shows the node's learned sets, and the write goes out
on the poll after.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness
from tests.fixtures.app_schemas import climate_bundle

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

NODE = "tst_node-1"  # learned_app's node running climate 0.1.0


@pytest.fixture
async def learned_harness() -> AsyncIterator[E2EHarness]:
    import src.composition.demo

    NodeFactory.compose(packs=[])
    try:
        harness = E2EHarness(use_test_clock=True, scenario="learned_app", app_factory=src.composition.demo.create_app)
        await harness.start()
        try:
            yield harness
        finally:
            await harness.shutdown()
    finally:
        NodeFactory.reset_templates()


async def _climate(harness: E2EHarness, node_id: str, prop: str) -> dict[str, object]:
    resp = await harness.client.get(f"/api/v1/nodes/{node_id}/advanced/values")
    assert resp.status_code == 200, resp.text
    block: dict[str, object] = resp.json()["data"]["values"]["climate"][prop]
    return block


async def test_a_pending_learned_write_lands_after_a_restart(learned_harness: E2EHarness) -> None:
    harness = learned_harness
    upload = await harness.client.post(
        "/api/v1/firmware/upload",
        files={"file": ("climate-0.1.0.fpk", climate_bundle(), "application/octet-stream")},
    )
    assert upload.status_code in (200, 201), upload.text
    await harness.advertise()
    await harness.poll()
    await harness.poll()
    wp = harness.node_id_for(NODE)
    before = (await _climate(harness, wp, "temp_high"))["reported"]
    assert before is not None

    await harness.drive_offline(NODE)
    assert await harness.write_property(wp, "climate.temp_high", 33.5) == 200

    await harness.restart_gateway()
    for _ in range(3):  # the node stays silent for a while after the restart
        await harness.poll()
    harness.node(NODE).online()
    await harness.advertise()
    for _ in range(4):
        await harness.poll()

    block = await _climate(harness, wp, "temp_high")
    assert block["reported"] == 33.5
    assert block["syncStatus"] == "synced"
