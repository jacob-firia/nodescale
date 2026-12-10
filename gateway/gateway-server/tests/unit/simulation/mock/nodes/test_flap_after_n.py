# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for FlapAfterNNode — deterministic responds-then-silent node.

FlapAfterNNode answers exactly `responses_before_drop` CoAP polls, then stops
responding (sleeps past RPC_TIMEOUT_SEC and returns None) so the gateway sees a
timeout and drives the node OFFLINE. Unlike ConnectivityIssueNode this is fully
deterministic; unlike RegisterThenDieNode the cutoff is an exact configurable N
rather than a random range.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, Mock, patch

import pytest

from src.simulation.mock.nodes.connectivity import FlapAfterNNode

pytestmark = pytest.mark.unit


def _make_flap_node(**kwargs: Any) -> FlapAfterNNode:
    """Create a FlapAfterNNode with mock RPC instances."""
    mock_coap = Mock()
    mock_coap.register_handler = Mock()
    mock_udp = Mock()
    mock_udp.register_handler = Mock()
    return FlapAfterNNode("test-flap-1", mock_coap, mock_udp, **kwargs)


class TestFlapAfterNNodeConstruction:
    def test_node_type_is_flap_after_n(self) -> None:
        node = _make_flap_node()
        assert node.node_type == "flap_after_n"

    def test_default_responses_before_drop_is_three(self) -> None:
        node = _make_flap_node()
        assert node.responses_before_drop == 3

    def test_responses_before_drop_is_configurable(self) -> None:
        node = _make_flap_node(responses_before_drop=5)
        assert node.responses_before_drop == 5

    def test_non_positive_count_means_immediate_silence(self) -> None:
        # Spec error-handling: non-positive count -> "never respond" rather than crash.
        node = _make_flap_node(responses_before_drop=0)
        assert node.responses_before_drop == 0
        node_neg = _make_flap_node(responses_before_drop=-4)
        assert node_neg.responses_before_drop == 0


class TestFlapAfterNNodeBehavior:
    async def test_responds_exactly_n_times_then_goes_silent(self) -> None:
        node = _make_flap_node(responses_before_drop=3)

        # Patch the base MockNode.handle_get so we observe whether the node
        # delegates (responds) without exercising the full feature-data path,
        # and patch asyncio.sleep so the 15s silence delay does not slow the test.
        with (
            patch(
                "src.simulation.mock.nodes.connectivity.MockNode.handle_get",
                new=AsyncMock(return_value={1: {"uptime": 1}}),
            ),
            patch("src.simulation.mock.nodes.connectivity.asyncio.sleep", new=AsyncMock()),
        ):
            # First N polls respond (non-None).
            for poll in range(3):
                result = await node.handle_get(Mock(), [])
                assert result is not None, f"poll {poll + 1} should respond"

            # Poll N+1 and beyond are silent (None) and flip the node offline.
            silent = await node.handle_get(Mock(), [])
            assert silent is None
            assert node.is_dead is True
            assert node.online is False

            again = await node.handle_get(Mock(), [])
            assert again is None

    async def test_zero_count_node_never_responds(self) -> None:
        node = _make_flap_node(responses_before_drop=0)
        with (
            patch(
                "src.simulation.mock.nodes.connectivity.MockNode.handle_get",
                new=AsyncMock(return_value={1: {"uptime": 1}}),
            ),
            patch("src.simulation.mock.nodes.connectivity.asyncio.sleep", new=AsyncMock()),
        ):
            result = await node.handle_get(Mock(), [])
            assert result is None
            assert node.is_dead is True

    def test_get_state_reports_flap_diagnostics(self) -> None:
        node = _make_flap_node(responses_before_drop=2)
        state = node.get_state()
        assert state.online is True
        assert state.extra["responses_before_drop"] == 2
        assert state.extra["response_count"] == 0
        assert state.extra["is_dead"] is False
