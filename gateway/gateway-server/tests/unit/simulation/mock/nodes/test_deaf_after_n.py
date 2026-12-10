# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for DeafAfterNNode — answers N polls, then registers without answering.

The node models a broken downlink: a node that still hears the gateway's
advertisements keeps re-registering, but the gateway's polls never reach it.
These tests pin the two halves of that shape — registration on every
advertisement while deaf, and no answer to any poll — plus the optional
recovery.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, Mock, patch

import pytest

from src.simulation.mock.nodes.connectivity import DeafAfterNNode

pytestmark = pytest.mark.unit

_ADV_ARGS = ["hash-1", 0, 0, 0.2]
_GATEWAY = ("fd00::1", 2112)


class _Clock:
    """Controllable epoch; sleeps are instant."""

    def __init__(self) -> None:
        self.now = 1_000.0

    def epoch(self) -> float:
        return self.now

    async def sleep(self, _seconds: float) -> None:
        return None


@pytest.fixture
def fake_clock() -> Any:
    fake = _Clock()
    with (
        patch("src.simulation.mock.nodes.connectivity.clock", fake),
        patch("src.simulation.mock.core.base_node.clock", fake),
    ):
        yield fake


def _make_node(**kwargs: Any) -> DeafAfterNNode:
    mock_coap = Mock()
    mock_coap.register_handler = Mock()
    mock_udp = Mock()
    mock_udp.register_handler = Mock()
    mock_udp.send_rpc = AsyncMock()
    return DeafAfterNNode("test-deaf-1", mock_coap, mock_udp, **kwargs)


def _answering_base() -> Any:
    return patch(
        "src.simulation.mock.nodes.connectivity.MockNode.handle_get",
        new=AsyncMock(return_value={1: {"uptime": 1}}),
    )


class TestDeafAfterNNodeConstruction:
    def test_node_type_is_deaf_after_n(self, fake_clock: Any) -> None:
        assert _make_node().node_type == "deaf_after_n"

    def test_defaults(self, fake_clock: Any) -> None:
        node = _make_node()
        assert node.responses_before_deaf == 3
        assert node.recover_after_s is None
        assert node.is_deaf is False

    def test_non_positive_count_means_deaf_from_the_start(self, fake_clock: Any) -> None:
        assert _make_node(responses_before_deaf=0).is_deaf is True
        assert _make_node(responses_before_deaf=-2).responses_before_deaf == 0


class TestDeafAfterNNodeBehavior:
    async def test_answers_n_polls_then_never_again(self, fake_clock: Any) -> None:
        node = _make_node(responses_before_deaf=2)
        with _answering_base():
            assert await node.handle_get(Mock(), []) is not None
            assert await node.handle_get(Mock(), []) is not None
            assert await node.handle_get(Mock(), []) is None
            assert node.is_deaf is True
            assert node.online is False
            for _ in range(5):
                assert await node.handle_get(Mock(), []) is None

    async def test_registers_on_every_advertisement_while_deaf(self, fake_clock: Any) -> None:
        node = _make_node(responses_before_deaf=0)
        for _ in range(4):
            await node.handle_advertisement(_GATEWAY, list(_ADV_ARGS))
        # The same advertisement hash each time: a normal node registers once.
        udp = node.udp_rpc
        assert udp is not None
        assert isinstance(udp.send_rpc, AsyncMock)
        assert udp.send_rpc.await_count == 4
        assert node.registrations_while_deaf == 4

    async def test_a_hearing_node_registers_once_per_advertisement_hash(self, fake_clock: Any) -> None:
        node = _make_node(responses_before_deaf=3)
        for _ in range(4):
            await node.handle_advertisement(_GATEWAY, list(_ADV_ARGS))
        udp = node.udp_rpc
        assert udp is not None
        assert isinstance(udp.send_rpc, AsyncMock)
        assert udp.send_rpc.await_count == 1

    async def test_recovers_after_the_configured_time(self, fake_clock: Any) -> None:
        node = _make_node(responses_before_deaf=0, recover_after_s=60)
        with _answering_base():
            assert await node.handle_get(Mock(), []) is None
            fake_clock.now += 61
            assert node.is_deaf is False
            assert await node.handle_get(Mock(), []) is not None
            assert node.online is True
