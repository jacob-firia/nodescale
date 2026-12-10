# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A discovered node's commissioning checklist, end to end on the reference application's mock fleet.

A fresh environment sensor misses its name and its sample interval (the one
envsns setting its spec marks commission). Writing the interval makes it
pending, then done once the node reports it back; renaming the node and
putting it in service complete the list.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

NODE = "tst_node-6"  # demo_default's nominal environmental sensor


@pytest.fixture
async def demo_harness() -> AsyncIterator[E2EHarness]:
    """The demo composition on the demo_default fleet (see test_demo_envsns_surface.py for why it is built so)."""
    import src.composition.demo

    NodeFactory.compose(packs=[])
    try:
        harness = E2EHarness(use_test_clock=True, scenario="demo_default", app_factory=src.composition.demo.create_app)
        await harness.start()
        try:
            yield harness
        finally:
            await harness.shutdown()
    finally:
        NodeFactory.reset_templates()


async def _checklist(harness: E2EHarness, node_id: str) -> dict[str, Any]:
    resp = await harness.client.get(f"/api/v1/commissioning/{node_id}/checklist")
    assert resp.status_code == 200, resp.text
    data: dict[str, Any] = resp.json()["data"]
    return data


def _missing(checklist: dict[str, Any]) -> list[str]:
    return [item["label"] for item in checklist["items"] if item["state"] != "done"]


async def test_a_node_is_complete_once_its_interval_syncs_and_it_is_named(demo_harness: E2EHarness) -> None:
    harness = demo_harness
    await harness.advertise()
    await harness.poll()
    wp = harness.node_id_for(NODE)

    fresh = await _checklist(harness, wp)
    assert fresh["nodeId"] == wp
    assert _missing(fresh) == ["Name", "Sample interval", "In service"]
    assert fresh["complete"] is False

    assert await harness.write_property(wp, "envsns.sample_interval", 30) == 200
    states = {i["label"]: i["state"] for i in (await _checklist(harness, wp))["items"]}
    assert states["Sample interval"] == "pending"

    await harness.wait_for_sync(NODE, "envsns", "sample_interval", "synced")
    assert _missing(await _checklist(harness, wp)) == ["Name", "In service"]

    resp = await harness.client.put(f"/api/v1/nodes/{wp}/name", json={"name": "Cold room east"})
    assert resp.status_code == 200, resp.text
    assert _missing(await _checklist(harness, wp)) == ["In service"]

    resp = await harness.client.patch(f"/api/v1/nodes/{wp}/commissioned", json={"isCommissioned": True})
    assert resp.status_code == 200, resp.text
    done = await _checklist(harness, wp)
    assert _missing(done) == []
    assert done["complete"] is True


async def test_an_unknown_node_has_no_checklist(demo_harness: E2EHarness) -> None:
    resp = await demo_harness.client.get("/api/v1/commissioning/node-nope/checklist")
    assert resp.status_code == 404
