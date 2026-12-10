# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for Node.mark_expected_down / is_expected_down / clear_expected_down."""

import time


def _make_node(device_id: str = "AA:BB:CC:DD:EE:FF"):
    from src.core.devices.node_domain import Node

    return Node(device_id)


def _now() -> float:
    return time.time()


class TestInitialState:
    def test_is_expected_down_false_by_default(self):
        node = _make_node()
        assert node.is_expected_down() is False

    def test_expected_down_status_none_by_default(self):
        node = _make_node()
        assert node.expected_down_status() is None


class TestMarkExpectedDown:
    def test_is_expected_down_true_within_window(self):
        node = _make_node()
        node.mark_expected_down(_now() + 300, "operator_reboot")
        assert node.is_expected_down() is True

    def test_status_reflects_cause_and_deadline(self):
        node = _make_node()
        deadline = _now() + 300
        node.mark_expected_down(deadline, "ota_install")
        status = node.expected_down_status()
        assert status is not None
        assert status.cause == "ota_install"
        assert abs(status.deadline_epoch - deadline) < 0.01

    def test_replaces_prior_state(self):
        node = _make_node()
        node.mark_expected_down(_now() + 300, "operator_reboot")
        node.mark_expected_down(_now() + 600, "ota_install")
        status = node.expected_down_status()
        assert status is not None
        assert status.cause == "ota_install"

    def test_is_expected_down_false_after_deadline_elapsed(self):
        node = _make_node()
        # Deadline in the past.
        node.mark_expected_down(_now() - 1, "operator_reboot")
        assert node.is_expected_down() is False

    def test_status_still_accessible_after_expiry(self):
        """Status object is NOT cleared on expiry — only is_expected_down returns False."""
        node = _make_node()
        node.mark_expected_down(_now() - 1, "operator_reboot")
        assert node.expected_down_status() is not None  # stale but accessible

    def test_ota_cause_stored_correctly(self):
        node = _make_node()
        node.mark_expected_down(_now() + 240, "ota_install")
        status = node.expected_down_status()
        assert status is not None
        assert status.cause == "ota_install"


class TestClearExpectedDown:
    def test_clear_removes_state(self):
        node = _make_node()
        node.mark_expected_down(_now() + 300, "operator_reboot")
        node.clear_expected_down()
        assert node.is_expected_down() is False
        assert node.expected_down_status() is None

    def test_clear_idempotent_when_not_set(self):
        node = _make_node()
        node.clear_expected_down()  # must not raise
        assert node.expected_down_status() is None


class TestTwoClockWindow:
    """Suppression starts at skip_from, not at arm time."""

    def test_not_suppressed_when_no_window(self):
        node = _make_node()
        assert node.is_poll_suppressed() is False

    def test_skip_from_defaults_to_immediate_suppression(self):
        node = _make_node()
        node.mark_expected_down(_now() + 300, "operator_reboot")
        assert node.is_poll_suppressed() is True

    def test_pending_window_is_expected_down_but_not_suppressed(self):
        node = _make_node()
        now = _now()
        node.mark_expected_down(now + 300, "operator_reboot", skip_from_epoch=now + 60)
        assert node.is_expected_down() is True
        assert node.is_poll_suppressed() is False

    def test_suppressed_once_skip_from_passes(self):
        node = _make_node()
        node.mark_expected_down(_now() + 300, "operator_reboot", skip_from_epoch=_now() - 1)
        assert node.is_poll_suppressed() is True

    def test_not_suppressed_after_deadline(self):
        node = _make_node()
        node.mark_expected_down(_now() - 1, "operator_reboot", skip_from_epoch=_now() - 100)
        assert node.is_poll_suppressed() is False
        assert node.is_expected_down() is False

    def test_status_carries_skip_from(self):
        node = _make_node()
        skip_from = _now() + 6
        node.mark_expected_down(_now() + 300, "ota_install", skip_from_epoch=skip_from)
        status = node.expected_down_status()
        assert status is not None
        assert abs(status.skip_from_epoch - skip_from) < 0.01
