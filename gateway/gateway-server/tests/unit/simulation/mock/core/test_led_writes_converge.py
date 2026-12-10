# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A write to a node LED is reported back, and stays reported.

``node.ledA1`` was held on the node and echoed; ``ledA2`` and ``ledB1`` were
re-rolled with ``sim_rng.choice`` on every poll and ignored writes entirely. That
combination is the worst shape a mock property can have: the gateway wrote the
desired value, the reported value came back as a coin flip, so the property never
converged and the retry engine re-sent it forever. Nothing was broken in the
gateway — the device it was talking to could not be commanded.

``node.ledB1`` is the property a bench check writes, because an LED
moves nothing. It is therefore also the
first property anyone would try locally, and the one most likely to make a
working gateway look broken.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import Mock, patch

import pytest

from src.mesh.features_desc import NODE_SET
from src.simulation.mock.core.base_node import MockNode

pytestmark = pytest.mark.unit

LED_PROPS = ("ledA1", "ledA2", "ledB1")


def _make_node() -> MockNode:
    mock_rpc = Mock()
    mock_rpc.register_handler = Mock()
    mock_udp = Mock()
    mock_udp.register_handler = Mock()
    with patch.object(MockNode, "_load_default_alarm_configs"):
        return MockNode("tst_node-1", mock_rpc, mock_udp)


@pytest.mark.parametrize("prop", LED_PROPS)
@pytest.mark.asyncio
async def test_a_write_is_reported_back(prop: str) -> None:
    node = _make_node()
    assert node._generate_node_data()[prop] is False

    await node._process_desired_properties({NODE_SET: {prop: True}})

    assert node._generate_node_data()[prop] is True


@pytest.mark.parametrize("prop", LED_PROPS)
@pytest.mark.asyncio
async def test_the_written_value_survives_repeated_polls(prop: str) -> None:
    """In one assertion: a property that re-rolled per poll would report
    the desired value only by luck, so the gateway would keep retrying."""
    node = _make_node()
    await node._process_desired_properties({NODE_SET: {prop: True}})

    reported = [node._generate_node_data()[prop] for _ in range(25)]

    assert all(reported), f"node.{prop} does not hold a written value across polls"


@pytest.mark.asyncio
async def test_the_leds_are_independent() -> None:
    """Three separate outputs on the board, not one state behind three names."""
    node = _make_node()
    await node._process_desired_properties({NODE_SET: {"ledA2": True}})

    data: dict[str, Any] = node._generate_node_data()

    assert data["ledA2"] is True
    assert data["ledA1"] is False
    assert data["ledB1"] is False
