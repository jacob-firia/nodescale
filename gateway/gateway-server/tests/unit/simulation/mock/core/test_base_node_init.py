# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for MockNode constructor parameter handling.

Locks in the contract that fw_coproc_cur defaults to the 0.0 "never reported"
sentinel while local-dev scenarios can opt into a non-zero coproc baseline.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import Mock, patch

from src.simulation.mock.core.base_node import MockNode


def _make_node(**kwargs: Any) -> MockNode:
    mock_rpc = Mock()
    mock_rpc.register_handler = Mock()
    mock_udp = Mock()
    mock_udp.register_handler = Mock()
    with patch.object(MockNode, "_load_default_alarm_configs"):
        return MockNode("test-node", mock_rpc, mock_udp, **kwargs)


class TestInitialCoprocVersion:
    """fw_coproc_cur initialization."""

    def test_default_is_zero_sentinel(self) -> None:
        """Default fw_coproc_cur stays 0.0 — the "never reported" sentinel unit tests rely on.

        Real firmware blocks coproc DFU until the device reports a current
        version; the 0.0 sentinel encodes "never reported" so the existing
        coproc trigger-guard tests keep working without a kwarg.
        """
        node = _make_node()
        assert node.fw_coproc_cur == 0.0

    def test_initial_coproc_version_overrides_default(self) -> None:
        """Scenarios pass initial_coproc_version to make coproc OTAs runnable."""
        node = _make_node(initial_coproc_version=0.1)
        assert node.fw_coproc_cur == 0.1

    def test_initial_coproc_version_keyword_only(self) -> None:
        """initial_coproc_version is keyword-only — no positional ambiguity."""
        node = _make_node(initial_coproc_version=2.0)
        assert node.fw_coproc_cur == 2.0
        # fw_main_cur is unaffected by the new kwarg.
        assert node.fw_main_cur == 0.2
