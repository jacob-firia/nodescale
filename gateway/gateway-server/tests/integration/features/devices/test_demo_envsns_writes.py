# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A setting written through the gateway really changes the reference application's mock sensor.

The envsensor mock applies envsns settings the way the application does, so a
write an operator, the settings box or an agent makes can be followed end to
end on the mock: a high-temperature threshold below the current reading syncs
and trips the alarm; restoring it returns the alarm to normal; acknowledging
clears the returned-to-normal bit. A value outside the spec's range is refused
by the gateway with that range, so nothing is held for the node and it keeps
its value (the node's own refusal is the mock's unit test).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

NODE = "tst_node-6"  # demo_default's nominal environmental sensor, about 22 C
TEMP_HIGH_BIT = 1 << 0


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


async def _envsns(harness: E2EHarness, node_id: str) -> dict[str, Any]:
    resp = await harness.client.get(f"/api/v1/nodes/{node_id}/advanced/values")
    assert resp.status_code == 200, resp.text
    values: dict[str, Any] = resp.json()["data"]["values"]["envsns"]
    return values


async def _reported(harness: E2EHarness, node_id: str, prop: str) -> Any:
    return (await _envsns(harness, node_id))[prop]["reported"]


async def test_a_threshold_write_syncs_trips_returns_and_is_acknowledged(demo_harness: E2EHarness) -> None:
    harness = demo_harness
    await harness.advertise()
    await harness.poll()
    await harness.poll()
    wp = harness.node_id_for(NODE)
    assert not await _reported(harness, wp, "alarms_active") & TEMP_HIGH_BIT

    assert await harness.write_property(wp, "envsns.temp_high", 15.0) == 200
    await harness.wait_for_sync(NODE, "envsns", "temp_high", "synced")
    await harness.poll()
    assert await _reported(harness, wp, "temp_high") == 15.0
    assert await _reported(harness, wp, "alarms_active") & TEMP_HIGH_BIT

    assert await harness.write_property(wp, "envsns.temp_high", 60.0) == 200
    await harness.wait_for_sync(NODE, "envsns", "temp_high", "synced")
    await harness.poll()
    assert not await _reported(harness, wp, "alarms_active") & TEMP_HIGH_BIT
    assert await _reported(harness, wp, "alarms_rtn") & TEMP_HIGH_BIT

    assert await harness.write_property(wp, "envsns.alarms_ack", TEMP_HIGH_BIT) == 200
    await harness.poll()
    await harness.poll()
    assert not await _reported(harness, wp, "alarms_rtn") & TEMP_HIGH_BIT


async def test_an_out_of_range_write_does_not_land(demo_harness: E2EHarness) -> None:
    harness = demo_harness
    await harness.advertise()
    await harness.poll()
    wp = harness.node_id_for(NODE)

    assert await harness.write_property(wp, "envsns.sample_interval", 5000) == 422
    for _ in range(3):
        await harness.poll()
    assert await _reported(harness, wp, "sample_interval") == 10
    sync = (await harness.client.get(f"/api/v1/nodes/{wp}/properties/sync")).json()["data"]["properties"]
    held = sync.get("envsns", {}).get("sample_interval", {})
    assert held.get("desired") in (None, 10), held
