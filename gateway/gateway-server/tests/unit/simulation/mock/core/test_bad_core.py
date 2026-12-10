# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The mock's bad core: the goal rules a node keeps after it reverts (bad_core.py)."""

from __future__ import annotations

import pytest

from src.core.firmware.constants import FwOtaError, FwOtaState
from src.simulation.mock.core.bad_core import give_bad_core, refuses_goal, run_trial
from src.simulation.mock.scenarios.factory import NodeFactory

pytestmark = pytest.mark.unit


@pytest.fixture
def node():
    NodeFactory.compose(packs=[])
    try:
        yield NodeFactory.create_node("tst_node-1", "firmware_update", {"initial_main_version": 0.2})
    finally:
        NodeFactory.reset_templates()


def test_a_node_with_no_bad_core_refuses_nothing(node) -> None:
    assert refuses_goal(node, 0.3) is False


def test_an_unreverted_bad_core_refuses_nothing(node) -> None:
    give_bad_core(node, 0.3)
    assert refuses_goal(node, 0.3) is False


@pytest.mark.asyncio
async def test_a_reverted_node_refuses_the_bad_version_until_a_goal_names_another(node, monkeypatch) -> None:
    async def no_wait(_seconds: float) -> None:
        return None

    monkeypatch.setattr("src.simulation.mock.core.bad_core.clock.sleep", no_wait)
    bad = give_bad_core(node, 0.3)
    previous = node.fw_main_cur

    assert await run_trial(node, 0.3) is True
    assert node.fw_main_cur == previous
    assert (node.fw_main_sta, node.fw_main_err) == (int(FwOtaState.ERROR), int(FwOtaError.REVERTED))
    assert bad.commits == 1
    assert refuses_goal(node, 0.3) is True
    assert refuses_goal(node, 0.30001) is True

    assert refuses_goal(node, 0.4) is False  # the operator moved on
    assert (node.fw_main_sta, node.fw_main_err) == (int(FwOtaState.IDLE), int(FwOtaError.NONE))
    assert refuses_goal(node, 0.3) is False


@pytest.mark.asyncio
async def test_another_version_runs_no_trial(node) -> None:
    give_bad_core(node, 0.3)
    assert await run_trial(node, 0.4) is False
