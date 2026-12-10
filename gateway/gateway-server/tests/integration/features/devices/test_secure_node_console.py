# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A secure node's refusal reaches the console terminal as the node sent it.

Boots the reference application on the E2E harness with the ``secure_demo``
fleet, where tst_node-2 and tst_node-4 answer the mesh as secure firmware
builds. The console terminal's ``POST /api/v1/nodes/{id}/cmd`` passes the
node's reply through untouched, so a ``py`` line shows the refusal from a
secure node and runs on a dev one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

REFUSAL = "refused: USB only in a secure build"


@pytest.fixture
async def secure_harness() -> AsyncIterator[E2EHarness]:
    # Imported here, not at module scope: importing the demo composition
    # composes the template registry without a product's packs, which must not leak into
    # tests collected alongside this one.
    import src.composition.demo

    NodeFactory.compose(packs=[])
    try:
        harness = E2EHarness(use_test_clock=True, scenario="secure_demo", app_factory=src.composition.demo.create_app)
        await harness.start()
        try:
            yield harness
        finally:
            await harness.shutdown()
    finally:
        NodeFactory.reset_templates()


async def _cmd(harness: E2EHarness, device_id: str, command: str) -> str:
    node_id = harness.node_id_for(device_id)
    resp = await harness.client.post(f"/api/v1/nodes/{node_id}/cmd", json={"command": command})
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["output"]


async def test_the_console_shows_a_secure_nodes_refusal_and_runs_a_dev_nodes_line(
    secure_harness: E2EHarness,
) -> None:
    harness = secure_harness
    await harness.advertise()
    await harness.poll()

    assert await _cmd(harness, "tst_node-2", "py print(1)") == REFUSAL
    assert await _cmd(harness, "tst_node-4", "wisun name Lab-Net-9") == REFUSAL
    assert harness.nodes["tst_node-4"].network_name != "Lab-Net-9"
    assert (await _cmd(harness, "tst_node-2", "wisun name")).startswith("Network Name: ")
    assert await _cmd(harness, "tst_node-1", "py print(1)") == "MOCK: py print(1)"
