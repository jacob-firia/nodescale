# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""An environment sensor is put in and out of service like any node whose kind has a service state.

``PATCH /nodes/{id}/commissioned`` serves any node whose kind declares a service
state, and the reference application's environment sensor does.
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


async def test_an_environment_sensor_is_put_in_and_out_of_service(demo_harness: E2EHarness) -> None:
    wp = demo_harness.node_id_for(NODE)
    for state in (True, False):
        resp = await demo_harness.client.patch(
            f"/api/v1/nodes/{wp}/commissioned", json={"isCommissioned": state, "reason": "settings box e2e"}
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["isCommissioned"] is state
