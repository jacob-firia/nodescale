# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The service state changes only through its audited route.

``node.commissioned`` is an RW_NV property like any other on the wire, so the
single-property write and the fleet job could each carry it and put a node in
or out of service with no actor, no reason and no confirm. On the reference
application's mock fleet each is refused, naming the route that records the
change, and the value the gateway holds for the node is unchanged.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from src.mesh.features_desc import NODE_SET
from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

NODE = "tst_node-6"  # demo_default's nominal environmental sensor


@pytest.fixture
async def demo_harness() -> AsyncIterator[E2EHarness]:
    import src.composition.demo

    NodeFactory.compose(packs=[])
    try:
        harness = E2EHarness(use_test_clock=True, scenario="demo_default", app_factory=src.composition.demo.create_app)
        await harness.start()
        try:
            await harness.advertise()
            await harness.poll()
            yield harness
        finally:
            await harness.shutdown()
    finally:
        NodeFactory.reset_templates()


async def _queued(harness: E2EHarness, wp: str) -> object:
    """The value the gateway holds for the node's service state (its boot report until a write)."""
    resp = await harness.client.get(f"/api/v1/nodes/{wp}/advanced/values")
    return resp.json()["data"]["values"].get(NODE_SET, {}).get("commissioned", {}).get("desired")


async def _in_service(harness: E2EHarness, wp: str) -> str:
    """The checklist's in-service item state, which only the audited route sets."""
    resp = await harness.client.get(f"/api/v1/commissioning/{wp}/checklist")
    items = resp.json()["data"]["items"]
    return next(item["state"] for item in items if item["kind"] == "in_service")


async def test_the_single_property_write_is_refused(demo_harness: E2EHarness) -> None:
    wp = demo_harness.node_id_for(NODE)
    before = await _queued(demo_harness, wp)

    resp = await demo_harness.client.patch(
        f"/api/v1/nodes/{wp}/advanced/properties/node/commissioned", json={"value": True}
    )

    assert resp.status_code == 409
    problem = resp.json()
    assert problem["type"] == "urn:problem-type:commissioned-write-not-audited"
    assert f"/nodes/{wp}/commissioned" in problem["detail"]
    assert await _queued(demo_harness, wp) == before
    assert await _in_service(demo_harness, wp) == "missing"


async def test_the_fleet_job_is_refused(demo_harness: E2EHarness) -> None:
    wp = demo_harness.node_id_for(NODE)
    before = await _queued(demo_harness, wp)

    resp = await demo_harness.client.post(
        "/api/v1/nodes/bulk/properties",
        json={"deviceIds": [wp], "properties": {NODE_SET: {"commissioned": True}}},
    )

    assert resp.status_code == 400
    assert "node.commissioned" in resp.json()["detail"]
    assert "/commissioned" in resp.json()["detail"]
    assert await _queued(demo_harness, wp) == before
    assert await _in_service(demo_harness, wp) == "missing"


async def test_the_audited_route_still_puts_it_in_service(demo_harness: E2EHarness) -> None:
    wp = demo_harness.node_id_for(NODE)

    resp = await demo_harness.client.patch(
        f"/api/v1/nodes/{wp}/commissioned", json={"isCommissioned": True, "reason": "installed"}
    )

    assert resp.status_code == 200
    assert await _in_service(demo_harness, wp) == "done"
