# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The site snapshot answers what the per-node routes answer, for every node on the reference application's mock fleet.

The snapshot is a read of existing queries, never a second computation: each
node's values are its ``/advanced/values`` with the labels and units of its
``/advanced/schema``, its checklist equals its
commissioning checklist route, and its alarms are the alarms still on the
node's list: the live ones and the returned ones no one has acknowledged.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture
async def demo_harness() -> AsyncIterator[E2EHarness]:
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


async def _data(harness: E2EHarness, path: str) -> Any:
    resp = await harness.client.get(path)
    assert resp.status_code == 200, f"{path}: {resp.text}"
    return resp.json()["data"]


def _expected_values(values: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    """Each property's value and sync state from its values block, its label and unit from its schema."""
    out: dict[str, Any] = {}
    for set_name, props in values.items():
        fs = schema["featureSets"].get(set_name) or {"properties": []}
        hints = {p["name"]: p.get("hints") or {} for p in fs["properties"]}
        out[set_name] = {}
        for name, info in props.items():
            entry = {
                "value": info["reported"],
                "label": hints.get(name, {}).get("label"),
                "unit": hints.get(name, {}).get("unit"),
                "desired": info["desired"],
                "syncStatus": info["syncStatus"],
                "stuck": True if info["stuck"] else None,
            }
            out[set_name][name] = {k: v for k, v in entry.items() if v is not None}
    return out


async def test_every_node_in_the_snapshot_matches_its_own_routes(demo_harness: E2EHarness) -> None:
    harness = demo_harness
    await harness.advertise()
    for _ in range(3):
        await harness.poll()

    snapshot = await _data(harness, "/api/v1/facts/snapshot")
    assert snapshot["asOf"]
    configs = await _data(harness, "/api/v1/nodes?pageSize=100")
    expected_ids = sorted(w["id"] for w in configs["items"])
    assert [n["nodeId"] for n in snapshot["nodes"]] == expected_ids
    assert expected_ids, "the demo fleet commissioned no node"

    alarms_seen = 0
    for node in snapshot["nodes"]:
        wp = node["nodeId"]
        values = await _data(harness, f"/api/v1/nodes/{wp}/advanced/values")
        schema = await _data(harness, f"/api/v1/nodes/{wp}/advanced/schema")
        assert node["values"] == _expected_values(values["values"], schema), wp
        assert (node["online"], node["quality"]) == (values["online"], values["quality"]), wp

        assert node["checklist"] == await _data(harness, f"/api/v1/commissioning/{wp}/checklist"), wp

        listed = {
            (a["alarmId"], a["type"], a["severity"], not a["active"])
            for status in ("active", "unacknowledged")
            for a in (await _data(harness, f"/api/v1/alarms?nodeId={wp}&status={status}&pageSize=100"))["items"]
        }
        # The same alarms with the same tier the console's alarm list shows.
        assert sorted(
            (a["alarmId"], a["type"], a["severity"], a["returnedToNormal"]) for a in node["alarms"]
        ) == sorted(listed), wp
        assert all(a["severity"] in {"critical", "warning", "info"} for a in node["alarms"]), wp
        alarms_seen += len(node["alarms"])

    # The demo fleet's offline node raises the offline alarm, so the comparison covers a real alarm.
    assert alarms_seen > 0


async def test_a_returned_alarm_stays_listed_until_it_is_acknowledged(demo_harness: E2EHarness) -> None:
    """A returned alarm is the one an operator, or an agent, may acknowledge: the snapshot lists it as returned."""
    harness = demo_harness
    await harness.advertise()

    async def hot_alarms() -> list[Any]:
        for _ in range(3):
            await harness.poll()
        snapshot = await _data(harness, "/api/v1/facts/snapshot")
        [node] = [n for n in snapshot["nodes"] if n["nodeId"] == "node-tst_node-7"]
        return [a for a in node["alarms"] if a["type"] == "high_temperature"]

    async def reading(air_temp: float) -> None:
        harness.nodes["tst_node-7"].set_reading(air_temp=air_temp)

    await reading(68.0)
    assert [a["returnedToNormal"] for a in await hot_alarms()] == [False]
    await reading(20.0)
    assert [a["returnedToNormal"] for a in await hot_alarms()] == [True]

    resp = await harness.client.post("/api/v1/nodes/node-tst_node-7/acknowledge-all", json={"userId": "tester"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["acknowledgedCount"] == 1
    assert await hot_alarms() == []
