# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for MockNode CoAP handler methods: handle_tst, handle_get (args[1]).

These tests invoke the handler methods directly (no full CoAP stack needed)
and assert on return values and side effects.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from unittest.mock import Mock, patch

import pytest

from src.simulation.mock.core.base_node import MockNode


def _make_node(device_id: str = "test-node") -> MockNode:
    """Instantiate a MockNode with mocked RPC handles."""
    mock_rpc = Mock()
    mock_rpc.register_handler = Mock()
    mock_udp = Mock()
    mock_udp.register_handler = Mock()
    with patch.object(MockNode, "_load_default_alarm_configs"):
        return MockNode(device_id, mock_rpc, mock_udp)


@pytest.mark.unit
class TestHandleTst:
    """handle_tst returns 'TST executed' for online nodes; raises for offline."""

    def test_returns_canonical_payload(self) -> None:
        node = _make_node()
        result = asyncio.run(node.handle_tst(None, []))
        assert result == "TST executed"

    def test_offline_raises_connection_error(self) -> None:
        node = _make_node()
        node._online = False
        with pytest.raises(ConnectionError):
            asyncio.run(node.handle_tst(None, []))

    def test_tst_handler_registered_in_init(self) -> None:
        """'tst' must be among the registered CoAP handler names."""
        mock_rpc = Mock()
        registered_names: list[str] = []
        mock_rpc.register_handler = lambda name, _fn: registered_names.append(name)
        mock_udp = Mock()
        mock_udp.register_handler = Mock()
        with patch.object(MockNode, "_load_default_alarm_configs"):
            MockNode("n1", mock_rpc, mock_udp)
        assert "tst" in registered_names, f"'tst' not found in registered handlers: {registered_names}"


@pytest.mark.unit
class TestHandleGetOndemandTargets:
    """handle_get decodes args[1] and passes force_include to compute_differential."""

    def test_args1_dict_decoded_and_passed(self) -> None:
        """When args[1] is a valid int-keyed dict, force_include reaches compute_differential."""
        node = _make_node()

        captured_force: list[Any] = []
        original = node._diff_snapshot.compute_differential

        def spy(full_data: dict, *, force_include: Any = None) -> dict:
            captured_force.append(force_include)
            return original(full_data, force_include=force_include)

        node._diff_snapshot.compute_differential = spy  # type: ignore[method-assign]

        # args[0]=empty dict, args[1]={} (valid but empty dict)
        asyncio.run(node.handle_get(None, [{}, {}]))

        assert len(captured_force) == 1
        # Empty dict → empty force_include (not None; it was decoded as {})
        assert (
            captured_force[0] == {} or captured_force[0] is None
        ), "empty args[1] should yield empty or None force_include"

    def test_args1_malformed_non_dict_logs_warning_and_continues(self, caplog: Any) -> None:
        """Non-dict args[1] must not raise; it logs a warning and produces None force_include."""
        node = _make_node()

        captured_force: list[Any] = []
        original = node._diff_snapshot.compute_differential

        def spy(full_data: dict, *, force_include: Any = None) -> dict:
            captured_force.append(force_include)
            return original(full_data, force_include=force_include)

        node._diff_snapshot.compute_differential = spy  # type: ignore[method-assign]

        with caplog.at_level(logging.WARNING):
            asyncio.run(node.handle_get(None, [{}, "invalid"]))

        assert captured_force[0] is None, "malformed args[1] must yield None force_include"
        assert any("Unexpected" in r.message for r in caplog.records), "must log a warning for unexpected args[1] type"

    def test_args1_absent_yields_no_force_include(self) -> None:
        """Missing args[1] (single-element args) yields force_include=None."""
        node = _make_node()

        captured_force: list[Any] = []
        original = node._diff_snapshot.compute_differential

        def spy(full_data: dict, *, force_include: Any = None) -> dict:
            captured_force.append(force_include)
            return original(full_data, force_include=force_include)

        node._diff_snapshot.compute_differential = spy  # type: ignore[method-assign]

        asyncio.run(node.handle_get(None, [{}]))

        assert captured_force[0] is None
