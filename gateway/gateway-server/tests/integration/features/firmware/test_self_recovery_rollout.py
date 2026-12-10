# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A rollout of a core that never confirms, on the mock mesh.

Boots the reference application on the E2E harness and gives tst_node-1 a bad
core (``simulation/mock/core/bad_core.py``): the node goes dark on it, puts its
previous core back by itself, and reports ``REVERTED``. The rollout must fail
that target for good, with the reason, and never send a second commit; while it
is open, the core the node went back to cannot be deleted from the library.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from src.simulation.mock.core.bad_core import give_bad_core
from src.simulation.mock.scenarios.factory import NodeFactory
from tests.e2e._harness import E2EHarness

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

NODE = "tst_node-1"
OLD, BAD = "0.2", "0.3"
_TICK_SECONDS = 60
_MAX_TICKS = 20


@pytest.fixture
async def demo_harness() -> AsyncIterator[E2EHarness]:
    # Imported here: the demo composition composes the template registry
    # without a product's packs, which must not leak into tests collected alongside this one.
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


async def _start(harness: E2EHarness, registers: bool) -> tuple[str, Any, Any]:
    await harness.advertise()
    await harness.poll()
    provider = harness.app.state.firmware_provider
    for version in (OLD, BAD):
        if not provider.has_firmware("main", version):
            provider.add_version("main", version, size_bytes=74000)
    node = harness.nodes[NODE]
    bad = give_bad_core(node, float(BAD), registers=registers, trial_sec=90.0)
    node_id = harness.node_id_for(NODE)
    body = {"nodeIds": [node_id], "firmwareTargets": {"main": BAD}, "stagePercentages": [100]}
    resp = await harness.client.post("/api/v1/firmware/rollouts", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]["rolloutId"], node, bad


async def _run(harness: E2EHarness, rollout_id: str, *, during: Any = None) -> dict[str, Any]:
    coordinator = harness.app.state.rollout_coordinator
    status: dict[str, Any] = {}
    for _ in range(_MAX_TICKS):
        await coordinator._process_rollouts()
        harness.advance_time(_TICK_SECONDS)
        await harness.poll_through(_TICK_SECONDS)
        status = (await harness.client.get(f"/api/v1/firmware/rollouts/{rollout_id}")).json()["data"]
        if status.get("status") in ("completed", "failed", "cancelled"):
            return status
        if during is not None:
            await during()
    pytest.fail(f"the rollout never ended: {status}")


async def _main(harness: E2EHarness, rollout_id: str) -> dict[str, Any]:
    resp = await harness.client.get(f"/api/v1/firmware/rollouts/{rollout_id}/devices")
    assert resp.status_code == 200, resp.text
    (device,) = resp.json()["data"]
    (proc,) = [p for p in device["processors"] if p["processor"] == "main"]
    return proc


def _commits(node: Any) -> int:
    return sum(1 for w in node.received_writes if w["property"] == "fwMainCmt" and float(w["value"]) > 0)


@pytest.mark.parametrize("registers", [False, True], ids=["dark", "registers"])
async def test_a_bad_core_reverts_and_the_target_fails_with_one_commit(
    demo_harness: E2EHarness, registers: bool
) -> None:
    harness = demo_harness
    rollout_id, node, bad = await _start(harness, registers)
    refused: list[int] = []

    async def delete_old() -> None:
        resp = await harness.client.delete(f"/api/v1/firmware/main/{OLD}")
        refused.append(resp.status_code)
        assert resp.status_code == 409, resp.text
        assert resp.json()["type"] == "urn:problem-type:firmware-retained"

    status = await _run(harness, rollout_id, during=delete_old)

    proc = await _main(harness, rollout_id)
    assert status["status"] == "failed", status
    assert proc["status"] == "failed"
    assert proc["errorCode"] == "node_reverted"
    assert "reverted by the node" in proc["errorMessage"]
    assert node.fw_main_cur == pytest.approx(float(OLD))
    assert bad.commits == 1
    assert _commits(node) == 1, node.received_writes
    assert refused, "the old core's delete was never tried while the rollout was open"

    resp = await harness.client.delete(f"/api/v1/firmware/main/{OLD}")
    assert resp.status_code in (200, 204), resp.text


async def test_a_node_awaiting_its_previous_core_is_held_with_no_second_commit(demo_harness: E2EHarness) -> None:
    harness = demo_harness
    rollout_id, node, bad = await _start(harness, registers=True)
    bad.ends = "awaiting"
    coordinator = harness.app.state.rollout_coordinator
    held: dict[str, Any] = {}
    for _ in range(_MAX_TICKS):
        await coordinator._process_rollouts()
        harness.advance_time(_TICK_SECONDS)
        await harness.poll_through(_TICK_SECONDS)
        status = (await harness.client.get(f"/api/v1/firmware/rollouts/{rollout_id}")).json()["data"]
        if (await _main(harness, rollout_id)).get("errorCode") == "awaiting_previous":
            held = status
            break
    assert held, "the node's REVERT_PENDING never reached the rollout"

    # Long past the stall timeout: still held, still one commit.
    for _ in range(40):
        await coordinator._process_rollouts()
        harness.advance_time(_TICK_SECONDS)
        await harness.poll_through(_TICK_SECONDS)
    status = (await harness.client.get(f"/api/v1/firmware/rollouts/{rollout_id}")).json()["data"]
    proc = await _main(harness, rollout_id)
    assert status["status"] not in ("completed", "failed"), status
    assert proc["status"] == "in_progress"
    assert proc["errorCode"] == "awaiting_previous"
    assert _commits(node) == 1, node.received_writes
    assert node.fw_main_cur == pytest.approx(float(BAD))
