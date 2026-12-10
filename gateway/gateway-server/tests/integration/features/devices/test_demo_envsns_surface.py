# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The demo product surfaces the envsns feature set end-to-end.

Proves that ``src.composition.demo`` — the demo
composition root (``create_app(packs=[])``) — boots the ``demo_default`` fleet,
polls its environmental-sensor node, and serves the ``envsns`` (key 64) feature
set on the shared-core ``GET /api/v1/nodes/{id}/advanced/schema`` endpoint.

That schema endpoint is the backend surface the demo web shell's per-app
generated client (``packs/demo/web``) consumes, so this test pins
that the demo product actually round-trips the demo-only ``envsns`` set that
``features_desc.py`` declares (key 64) and the ``envsensor`` mock node
reports — the demo web shell's typed twin/schema surface derives from
this snapshot.

Boots the demo product on the shared ``E2EHarness``: the fixture (a) composes the
mock-template registry with no pack (``NodeFactory.compose(packs=[])``), so ``envsensor``
builds from the core baseline, and (b) hands the harness
``src.composition.demo.create_app`` as its ``app_factory``, so it boots the demo
composition.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture
async def demo_harness() -> AsyncIterator[E2EHarness]:
    """Boot the demo product on the E2E harness with the demo fleet.

    ``NodeFactory.compose(packs=[])`` registers only the core baseline, so
    ``demo_default``'s ``envsensor`` nodes build from it, and passing
    ``src.composition.demo.create_app`` as the harness's ``app_factory`` makes its
    ``LifespanRunner`` boot the demo composition. The teardown resets the registry
    so this process-global compose does not leak into sibling tests: the next test
    composes its own product before it builds a node.

    ``src.composition.demo`` is imported lazily *here*, not at module scope, on purpose:
    its module body runs ``app = create_app()``, which composes the NodeFactory as a
    side effect. At module scope that fires at pytest **collection**, leaving the
    registry composed for the demo under any later test in the same session that
    builds another product's fleet — e.g. ``-m golden``, which deselects this
    integration test yet still collects the file. Deferring the import to
    fixture setup keeps the compose inside this test's own lifetime, mirroring the
    reversible ``_demo_composition`` in ``tests/golden/test_golden_master_demo.py``.
    """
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
        # Reset (not recompose), so the next test starts uncomposed and composes
        # its own product: the precedent teardown in
        # tests/golden/test_golden_master_demo.py.
        NodeFactory.reset_templates()


async def test_demo_product_serves_envsns_feature_schema(demo_harness: E2EHarness) -> None:
    """A polled demo envsensor node reports ``envsns`` on the advanced-schema surface."""
    harness = demo_harness
    await harness.advertise()
    # Two poll cycles: the first registers/accumulates feature data, and one more
    # guards against a flaky-node poll landing before the envsensor's own reply.
    await harness.poll()
    await harness.poll()

    client = harness.client
    listing = await client.get("/api/v1/nodes")
    assert listing.status_code == 200, listing.text
    nodes = listing.json()["data"]["items"]
    assert nodes, "demo_default fleet produced no nodes after poll"

    # Locate the envsns node via the shared-core advanced/schema endpoint the
    # demo web shell consumes — feature_sets is keyed by feature-set name.
    envsns_node_id: str | None = None
    for node in nodes:
        node_id = node["id"]
        resp = await client.get(f"/api/v1/nodes/{node_id}/advanced/schema")
        assert resp.status_code == 200, resp.text
        if "envsns" in resp.json()["data"]["featureSets"]:
            envsns_node_id = node_id
            break

    assert envsns_node_id is not None, (
        "no demo_default node reported the envsns feature set after poll; "
        f"nodes={[w['id'] for w in nodes]}"
    )

    # Spec-literal assertion on the located envsns node's schema surface.
    resp = await client.get(f"/api/v1/nodes/{envsns_node_id}/advanced/schema")
    body = resp.json()
    assert "envsns" in body["data"]["featureSets"]


async def _env_sensor_view_models(harness: E2EHarness) -> list[dict]:
    resp = await harness.client.get("/api/v1/devices/view-models", params={"pageSize": 200})
    assert resp.status_code == 200, resp.text
    return [vm for vm in resp.json()["data"]["items"] if vm["kind"] == "env_sensor"]


async def test_demo_serves_the_env_sensor_device_kind(demo_harness: E2EHarness) -> None:
    """An envsns node is the env_sensor kind, with the sensor screen's state in its view model."""
    harness = demo_harness
    await harness.advertise()
    await harness.poll()
    await harness.poll()

    sensors = await _env_sensor_view_models(harness)
    assert sensors, "no env_sensor view model after polling the demo fleet"
    env = sensors[0]["envSensor"]
    assert env["airTemp"] is not None
    assert env["humidity"] is not None
    assert env["tempHigh"] is not None
    assert [c["id"] for c in env["conditions"]] == ["temp_high", "temp_low", "hum_high", "hum_low", "board_absent"]
    # The single-device route serves the same variant.
    one = await harness.client.get(f"/api/v1/devices/{sensors[0]['id']}/view-model")
    assert one.status_code == 200, one.text
    assert one.json()["data"]["kind"] == "env_sensor"


async def test_demo_serves_the_env_sensor_trends(demo_harness: E2EHarness) -> None:
    """Every poll of an envsns node adds a temperature/humidity sample to its trend."""
    harness = demo_harness
    await harness.advertise()
    for _ in range(3):
        await harness.poll()

    (sensor, *_) = await _env_sensor_view_models(harness)
    resp = await harness.client.get(f"/api/v1/devices/{sensor['id']}/environment-trends", params={"hours": 12})
    assert resp.status_code == 200, resp.text
    trends = resp.json()["data"]
    assert trends["periodHours"] == 12
    assert len(trends["samples"]) >= 2
    sample = trends["samples"][-1]
    assert set(sample) == {"at", "airTemp", "humidity"}
    assert sample["airTemp"] == pytest.approx(sensor["envSensor"]["airTemp"], abs=1.0)
    # The hourly window rolls with the wall clock, and this harness runs on its
    # test clock, so only the samples are asserted here (the unit tests cover the
    # hourly averages).
    assert len(trends["temperature"]) == len(trends["humidity"])

    missing = await harness.client.get("/api/v1/devices/no-such-device/environment-trends")
    assert missing.status_code == 404
