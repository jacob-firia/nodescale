# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A node's transmit powers through the gateway API.

node.txPwrMain and node.txPwrCoproc are settings in dBm the node keeps in NV. The gateway takes a write
inside the range the core spec gives (the node's own bounds: the data
model's NODE_TX_POWER_LEAST up to each radio's ceiling, which is its default)
and refuses one outside it, naming the range; on the mock fleet a write
inside it syncs. node.txPwrFallback is read-only and says which radios run a
transmit power fallback.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from src.mesh import NODE_SET, PropAccess
from src.mesh.compiled_specs import compiled_set_hints
from src.mesh.features_desc import get_registry
from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

NODE = "tst_node-6"  # demo_default's nominal environmental sensor
# Each setting and its ceiling, dBm: the radio's default, the power it runs
# with none written. Turning a radio up past it is never offered, so a part
# that delivers more does not run above what the device is certified at.
CEILINGS = {"txPwrMain": 20, "txPwrCoproc": 10}
PROPS = tuple(CEILINGS)


def _constant(name: str) -> int:
    node = get_registry().features[NODE_SET]
    value = next(c.value for c in node.constants if c.name == name)
    return int(value)


def test_the_spec_range_is_the_nodes_own_bounds_and_holds_the_defaults() -> None:
    least = _constant("NODE_TX_POWER_LEAST")
    most = {"txPwrMain": _constant("NODE_TX_POWER_MAIN_MOST"), "txPwrCoproc": _constant("NODE_TX_POWER_COPROC_MOST")}
    props = compiled_set_hints()[NODE_SET]["props"]
    node = get_registry().features[NODE_SET]
    for name in PROPS:
        prop = node.get_prop_by_name(name)
        hints = props[str(prop.key)]
        assert (hints["min"], hints["max"], hints["unit"]) == (least, most[name], "dBm"), name
        assert least <= prop.init_value <= most[name], name


def test_each_radio_tops_out_at_its_default() -> None:
    node = get_registry().features[NODE_SET]
    assert _constant("NODE_TX_POWER_MAIN_MOST") == _constant("NODE_TX_POWER_MAIN_DEFAULT") == CEILINGS["txPwrMain"]
    assert _constant("NODE_TX_POWER_COPROC_MOST") == _constant("NODE_TX_POWER_COPROC_DEFAULT") == CEILINGS["txPwrCoproc"]
    for name, ceiling in CEILINGS.items():
        assert node.get_prop_by_name(name).init_value == ceiling, name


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
async def test_a_power_above_the_ceiling_is_refused_naming_it(demo_harness: E2EHarness, prop: str) -> None:
    wp = demo_harness.node_id_for(NODE)
    ceiling = CEILINGS[prop]
    url = f"/api/v1/nodes/{wp}/advanced/properties/{NODE_SET}/{prop}"
    for value in (ceiling + 1, 20 if ceiling < 20 else 25):
        resp = await demo_harness.client.patch(url, json={"value": value})
        assert resp.status_code == 400, resp.json()
        assert f"{prop}: must be between -20 and {ceiling}" in resp.json()["detail"]


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize("prop", PROPS)
async def test_the_ceiling_itself_is_written_and_syncs(demo_harness: E2EHarness, prop: str) -> None:
    wp = demo_harness.node_id_for(NODE)
    assert await demo_harness.write_property(wp, f"{NODE_SET}.{prop}", -6) == 200
    await demo_harness.wait_for_sync(NODE, NODE_SET, prop, "synced")
    assert await demo_harness.write_property(wp, f"{NODE_SET}.{prop}", CEILINGS[prop]) == 200
    for _ in range(6):
        await demo_harness.poll()
    info = await demo_harness.wait_for_sync(NODE, NODE_SET, prop, "synced")
    assert (info["desired"], info["reported"]) == (CEILINGS[prop], CEILINGS[prop]), info


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize("prop", PROPS)
async def test_a_power_below_the_range_is_refused_and_its_floor_is_written(demo_harness: E2EHarness, prop: str) -> None:
    wp = demo_harness.node_id_for(NODE)
    url = f"/api/v1/nodes/{wp}/advanced/properties/{NODE_SET}/{prop}"
    resp = await demo_harness.client.patch(url, json={"value": -21})
    assert resp.status_code == 400, resp.json()
    assert f"{prop}: must be between -20 and {CEILINGS[prop]}" in resp.json()["detail"]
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
@pytest.mark.parametrize("value", [11, 20, -21])
async def test_the_fleet_route_refuses_a_power_outside_the_range(demo_harness: E2EHarness, value: int) -> None:
    resp = await demo_harness.client.post(
        "/api/v1/nodes/bulk/properties",
        json={"deviceIds": [NODE], "properties": {NODE_SET: {"txPwrCoproc": value}}},
    )
    assert resp.status_code == 400, resp.json()
    assert "txPwrCoproc: must be between -20 and 10" in resp.json()["detail"]


async def _node_reported(harness: E2EHarness, wp: str, prop: str) -> Any:
    resp = await harness.client.get(f"/api/v1/nodes/{wp}/advanced/values")
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["values"][NODE_SET][prop]["reported"]


def test_the_fallback_is_a_read_only_state_with_a_bit_per_radio() -> None:
    node = get_registry().features[NODE_SET]
    prop = node.get_prop_by_name("txPwrFallback")
    assert not prop.access & PropAccess.WRITE
    assert prop.init_value == 0
    assert (_constant("NODE_TX_POWER_FALLBACK_MAIN"), _constant("NODE_TX_POWER_FALLBACK_COPROC")) == (1, 2)
    hints = compiled_set_hints()[NODE_SET]["props"][str(prop.key)]
    assert hints["kind"] == "state"
    assert hints["enum"] == {"0": "None", "1": "Wi-SUN", "2": "Thread", "3": "Wi-SUN and Thread"}


@pytest.mark.integration
@pytest.mark.asyncio
async def test_the_fallback_is_served_and_reads_none_from_a_mock_node(demo_harness: E2EHarness) -> None:
    wp = demo_harness.node_id_for(NODE)
    assert await demo_harness.write_property(wp, f"{NODE_SET}.txPwrCoproc", -20) == 200
    await demo_harness.wait_for_sync(NODE, NODE_SET, "txPwrCoproc", "synced")
    assert await _node_reported(demo_harness, wp, "txPwrFallback") == 0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_the_fallback_refuses_a_write(demo_harness: E2EHarness) -> None:
    wp = demo_harness.node_id_for(NODE)
    resp = await demo_harness.client.patch(
        f"/api/v1/nodes/{wp}/advanced/properties/{NODE_SET}/txPwrFallback", json={"value": 0}
    )
    assert resp.status_code == 400, resp.json()
    assert "Property is read-only: txPwrFallback" in str(resp.json()), resp.json()
