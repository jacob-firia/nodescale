# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for expectedDownState field in NodeViewModel."""

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.unit


def _make_node_with_expected_down(is_down: bool, cause: str = "operator_reboot", expired: bool = False):
    node = MagicMock()
    node.feature_set_names = []
    # Nothing polled yet, so a real Node has no role to report. Stating it keeps
    # the generic variant an assertion rather than an accident of MagicMock's
    # auto-attributes, since the builder reads `device_type`, not the accumulator.
    node.device_type = None
    node.device_id = "AA:BB:CC:DD:EE:FF"
    node.is_online = True

    now_ts = datetime.now(UTC).timestamp()
    if is_down:
        from src.core.devices.entities.expected_down import ExpectedDownStatus

        if expired:
            status = ExpectedDownStatus(
                deadline_epoch=now_ts - 10,  # already past
                cause=cause,  # type: ignore[arg-type]
                set_at_epoch=now_ts - 300,
            )
        else:
            status = ExpectedDownStatus(
                deadline_epoch=now_ts + 180,
                cause=cause,  # type: ignore[arg-type]
                set_at_epoch=now_ts,
            )
        node.is_expected_down.return_value = not expired
        node.expected_down_status.return_value = status
    else:
        node.is_expected_down.return_value = False
        node.expected_down_status.return_value = None

    return node


class TestExpectedDownChip:
    def _call_helper(self, node):
        from src.core.devices.rules.build_node_view_model import _build_expected_down_chip

        now = datetime.now(UTC)
        return _build_expected_down_chip(node, now)

    def test_returns_none_when_not_expected_down(self):
        node = _make_node_with_expected_down(False)
        assert self._call_helper(node) is None

    def test_returns_rebooting_chip_for_operator_reboot(self):
        node = _make_node_with_expected_down(True, cause="operator_reboot")
        chip = self._call_helper(node)
        assert chip is not None
        assert chip.label == "Rebooting…"
        assert chip.cause == "operator_reboot"

    def test_returns_updating_chip_for_ota_install(self):
        node = _make_node_with_expected_down(True, cause="ota_install")
        chip = self._call_helper(node)
        assert chip is not None
        assert chip.label == "Updating…"
        assert chip.cause == "ota_install"

    def test_elapsed_and_total_are_non_negative(self):
        node = _make_node_with_expected_down(True)
        chip = self._call_helper(node)
        assert chip is not None
        assert chip.elapsed_seconds >= 0
        assert chip.expected_total_seconds >= 1

    def test_returns_none_when_deadline_expired(self):
        node = _make_node_with_expected_down(True, expired=True)
        assert self._call_helper(node) is None

    def test_deadline_iso_is_utc(self):
        node = _make_node_with_expected_down(True)
        chip = self._call_helper(node)
        assert chip is not None
        assert chip.deadline_iso.tzinfo is not None
