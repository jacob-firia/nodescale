# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A node's transmit powers, node.txPwrMain and node.txPwrCoproc, through the gateway API.

Each is a setting in dBm the node keeps in NV. The gateway takes a write
inside the range the core spec gives (the node's own bounds, the data
model's NODE_TX_POWER_LEAST and NODE_TX_POWER_MOST) and refuses one outside
it, naming the range; on the mock fleet a write inside it syncs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from src.mesh import NODE_SET
from src.mesh.compiled_specs import compiled_set_hints
from src.mesh.features_desc import get_registry
from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

NODE = "tst_node-6"  # demo_default's nominal environmental sensor
PROPS = ("txPwrMain", "txPwrCoproc")


def _constant(name: str) -> int:
    node = get_registry().features[NODE_SET]
    value = next(c.value for c in node.constants if c.name == name)
    return int(value)


def test_the_spec_range_is_the_nodes_own_bounds_and_holds_the_defaults() -> None:
    least, most = _constant("NODE_TX_POWER_LEAST"), _constant("NODE_TX_POWER_MOST")
    props = compiled_set_hints()[NODE_SET]["props"]
    node = get_registry().features[NODE_SET]
    for name in PROPS:
        prop = node.get_prop_by_name(name)
        hints = props[str(prop.key)]
        assert (hints["min"], hints["max"], hints["unit"]) == (least, most, "dBm"), name
        assert least <= prop.init_value <= most, name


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


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize("prop", PROPS)
async def test_a_power_outside_the_range_is_refused_naming_it(demo_harness: E2EHarness, prop: str) -> None:
    wp = demo_harness.node_id_for(NODE)
    resp = await demo_harness.client.patch(
        f"/api/v1/nodes/{wp}/advanced/properties/{NODE_SET}/{prop}", json={"value": 25}
    )
    assert resp.status_code == 400, resp.json()
    assert f"{prop}: must be between -20 and 20" in resp.json()["detail"]


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize("prop", PROPS)
async def test_a_power_below_the_range_is_refused_and_its_floor_is_written(demo_harness: E2EHarness, prop: str) -> None:
    wp = demo_harness.node_id_for(NODE)
    url = f"/api/v1/nodes/{wp}/advanced/properties/{NODE_SET}/{prop}"
    resp = await demo_harness.client.patch(url, json={"value": -21})
    assert resp.status_code == 400, resp.json()
    assert f"{prop}: must be between -20 and 20" in resp.json()["detail"]
    resp = await demo_harness.client.patch(url, json={"value": -20})
    assert resp.status_code == 200, resp.json()
    for _ in range(6):
        await demo_harness.poll()
    info = await demo_harness.wait_for_sync(NODE, NODE_SET, prop, "synced")
    assert (info["desired"], info["reported"]) == (-20, -20), info


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize("prop", PROPS)
async def test_a_power_inside_the_range_is_written_and_syncs(demo_harness: E2EHarness, prop: str) -> None:
    wp = demo_harness.node_id_for(NODE)
    assert await demo_harness.write_property(wp, f"{NODE_SET}.{prop}", -6) == 200
    await demo_harness.wait_for_sync(NODE, NODE_SET, prop, "synced")


@pytest.mark.integration
@pytest.mark.asyncio
async def test_a_batch_write_refuses_the_power_outside_the_range_and_writes_the_other(
    demo_harness: E2EHarness,
) -> None:
    wp = demo_harness.node_id_for(NODE)
    resp = await demo_harness.client.put(
        f"/api/v1/nodes/{wp}/properties",
        json={
            "properties": {NODE_SET: {"txPwrMain": -21, "txPwrCoproc": -6}},
            "sourceKind": "operator",
            "sourceSubsystem": "operator.device_control",
        },
    )
    body = resp.json()
    assert resp.status_code == 422, body
    assert "Rejected 1 property: node: txPwrMain: must be between -20 and 20" in body["detail"]
    for _ in range(6):
        await demo_harness.poll()
    coproc = await demo_harness.wait_for_sync(NODE, NODE_SET, "txPwrCoproc", "synced")
    assert (coproc["desired"], coproc["reported"]) == (-6, -6), coproc
    main = await demo_harness.wait_for_sync(NODE, NODE_SET, "txPwrMain", "synced")
    assert (main["desired"], main["reported"]) == (20, 20), main


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize("value", [25, -21])
async def test_the_fleet_route_refuses_a_power_outside_the_range(demo_harness: E2EHarness, value: int) -> None:
    resp = await demo_harness.client.post(
        "/api/v1/nodes/bulk/properties",
        json={"deviceIds": [NODE], "properties": {NODE_SET: {"txPwrCoproc": value}}},
    )
    assert resp.status_code == 400, resp.json()
    assert "txPwrCoproc: must be between -20 and 20" in resp.json()["detail"]
