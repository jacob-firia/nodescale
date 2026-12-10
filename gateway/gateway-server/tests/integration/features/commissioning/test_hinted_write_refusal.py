# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A write outside a property's hinted range or choices is refused with a 422 naming them.

On the reference application's mock fleet: the environment sensor's sample
interval is hinted 1 to 3600 s and its alarm hysteresis 0 to 20, so 99999 s
and 25 are refused at once, while 30 s is accepted. (Choices are checked the
same way; no writable number of the reference application has them, so the
unit tests cover them.)
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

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


async def _put(harness: E2EHarness, wp: str, props: dict[str, dict[str, object]]) -> tuple[int, dict]:
    resp = await harness.client.put(
        f"/api/v1/nodes/{wp}/properties",
        json={"properties": props, "sourceKind": "operator", "sourceSubsystem": "operator.device_control"},
    )
    return resp.status_code, resp.json()


async def test_a_value_outside_the_hinted_range_is_refused_naming_it(demo_harness: E2EHarness) -> None:
    wp = demo_harness.node_id_for(NODE)
    status, body = await _put(demo_harness, wp, {"envsns": {"sample_interval": 99999}})
    assert status == 422, body
    assert body["errors"] == [{"featureSet": "envsns", "reason": "sample_interval: must be between 1 and 3600"}]


async def test_a_float_outside_its_hinted_range_is_refused(demo_harness: E2EHarness) -> None:
    wp = demo_harness.node_id_for(NODE)
    status, body = await _put(demo_harness, wp, {"envsns": {"alarm_hyst": 25.0}})
    assert status == 422, body
    assert "alarm_hyst: must be between 0 and 20" in body["detail"]


async def test_a_value_inside_the_range_is_written(demo_harness: E2EHarness) -> None:
    wp = demo_harness.node_id_for(NODE)
    assert await demo_harness.write_property(wp, "envsns.sample_interval", 30) == 200
    await demo_harness.wait_for_sync(NODE, "envsns", "sample_interval", "synced")


async def test_the_consoles_single_property_write_is_refused_the_same_way(demo_harness: E2EHarness) -> None:
    wp = demo_harness.node_id_for(NODE)
    resp = await demo_harness.client.patch(
        f"/api/v1/nodes/{wp}/advanced/properties/envsns/sample_interval", json={"value": 99999}
    )
    # This route answers 400 for every invalid value, a wrong type included; the range keeps that status.
    assert resp.status_code == 400, resp.text
    assert "sample_interval: must be between 1 and 3600" in resp.json()["detail"]
