# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``ExpectedDownWindows``: when a node is expected to go silent.

Delivery arms the reboot window or sets the install marker; a reported
download activates the marker; a poll failure inside a window, or the first
after a seen download, is expected. The transport's side (that it hands
these over and counts nothing for an expected failure) is in
``tests/unit/mesh/test_expected_down_port.py``.
"""

from __future__ import annotations

import time
from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.devices.node_domain import Node, NodeRegistry
from src.core.devices.use_cases.services.expected_down_windows import ExpectedDownWindows
from src.mesh.features_desc import NODE_SET
from src.mesh.gateway import MeshGateway

pytestmark = pytest.mark.unit

MAC = "AA:BB:CC:DD:EE:FF"
OTHER = "11:22:33:44:55:66"


def _settings(**overrides: Any) -> dict[str, Any]:
    """The mesh gateway's defaults for the windows, with ``overrides``."""
    defaults = MeshGateway._default_config()
    return {**defaults, **overrides}


def _windows(**overrides: Any) -> tuple[ExpectedDownWindows, Node]:
    registry = NodeRegistry()
    node = Node(MAC)
    registry._nodes[MAC] = node
    return ExpectedDownWindows(registry, settings=lambda: _settings(**overrides)), node


def _twin(sync_state: Any = None) -> Any:
    twin = MagicMock()
    twin.mac = MAC
    twin.get_property_sync_state.return_value = sync_state
    return twin


def _sourced(kind: str) -> Any:
    state = MagicMock()
    state.source_kind = kind
    return state


def _seen_download(windows: ExpectedDownWindows) -> None:
    windows.on_writes_delivered(_twin(_sourced("operator")), {NODE_SET: {"fwMainSet": 2.0}})
    windows.on_report(MAC, {NODE_SET: {"fwMainPct": 42}})


class TestRebootWindow:
    def test_skip_from_is_delivery_plus_tmo_plus_slack(self) -> None:
        windows, node = _windows()
        before = time.time()

        windows.arm_reboot_window(MAC, 5)

        status = node.expected_down_status()
        assert status is not None
        assert status.cause == "operator_reboot"
        assert abs(status.skip_from_epoch - (before + 6)) < 0.5
        assert abs(status.deadline_epoch - (status.skip_from_epoch + 180)) < 0.01
        # Polls continue during the countdown:
        assert node.is_expected_down() is True
        assert node.is_poll_suppressed() is False

    def test_the_rejoin_window_comes_from_the_settings(self) -> None:
        windows, node = _windows(reboot_rejoin_window=1, reboot_latch_slack=0)

        windows.arm_reboot_window(MAC, 1)

        status = node.expected_down_status()
        assert status is not None
        assert abs(status.deadline_epoch - status.skip_from_epoch - 1) < 0.01

    def test_unknown_device_is_silent_noop(self) -> None:
        windows, _node = _windows()
        windows.arm_reboot_window(OTHER, 5)  # must not raise

    def test_delivered_reboot_tmo_arms_a_pending_window(self) -> None:
        windows, node = _windows()

        windows.on_writes_delivered(_twin(), {NODE_SET: {"rebootTmo": 5}})

        status = node.expected_down_status()
        assert status is not None
        assert status.cause == "operator_reboot"
        assert status.skip_from_epoch > time.time()  # polls continue until reset
        assert node.is_poll_suppressed() is False

    def test_zero_reboot_tmo_does_not_arm(self) -> None:
        windows, node = _windows()

        windows.on_writes_delivered(_twin(), {NODE_SET: {"rebootTmo": 0}})

        assert node.expected_down_status() is None


class TestInstallWindow:
    def test_suppression_starts_immediately(self) -> None:
        windows, node = _windows()
        before = time.time()

        windows.arm_install_window(MAC)

        status = node.expected_down_status()
        assert status is not None
        assert status.cause == "ota_install"
        assert node.is_poll_suppressed() is True
        assert abs(status.deadline_epoch - (before + 240)) < 0.5

    def test_unknown_device_is_silent_noop(self) -> None:
        windows, _node = _windows()
        windows.arm_install_window(OTHER)  # must not raise


class TestInstallMarker:
    """set (delivery) → activate (download seen) → convert (failure) | expire (TTL)."""

    def test_no_marker_never_converts(self) -> None:
        windows, node = _windows()

        assert windows.failure_is_expected(MAC, "timeout") is False
        assert node.expected_down_status() is None

    def test_delivered_but_no_download_seen_does_not_convert(self) -> None:
        windows, node = _windows()
        windows.on_writes_delivered(_twin(_sourced("operator")), {NODE_SET: {"fwMainSet": 2.0}})

        assert windows.failure_is_expected(MAC, "timeout") is False
        assert node.expected_down_status() is None

    def test_a_seen_download_makes_the_next_failure_the_install_reboot(self) -> None:
        windows, node = _windows()
        _seen_download(windows)

        assert windows.failure_is_expected(MAC, "ConnectionError") is True

        status = node.expected_down_status()
        assert status is not None
        assert status.cause == "ota_install"
        assert node.is_poll_suppressed() is True

    def test_the_marker_is_consumed_by_its_conversion(self) -> None:
        windows, node = _windows()
        _seen_download(windows)
        windows.failure_is_expected(MAC, "timeout")
        node.clear_expected_down()

        assert windows.failure_is_expected(MAC, "timeout") is False

    def test_a_replayed_stored_value_sets_no_marker(self) -> None:
        """A stored value pushed again on reconnect (source "sync") is no new install."""
        windows, _node = _windows()
        windows.on_writes_delivered(_twin(_sourced("sync")), {NODE_SET: {"fwMainSet": 2.0}})
        windows.on_report(MAC, {NODE_SET: {"fwMainPct": 42}})

        assert windows.failure_is_expected(MAC, "timeout") is False

    def test_a_write_with_no_recorded_source_sets_a_marker(self) -> None:
        windows, _node = _windows()
        windows.on_writes_delivered(_twin(None), {NODE_SET: {"fwMainSet": 2.0}})
        windows.on_report(MAC, {NODE_SET: {"fwMainPct": 42}})

        assert windows.failure_is_expected(MAC, "timeout") is True

    def test_the_coprocessor_image_sets_no_marker(self) -> None:
        """An install on the second processor keeps the mesh radio up: no suppression."""
        windows, _node = _windows()
        windows.on_writes_delivered(_twin(_sourced("operator")), {NODE_SET: {"fwCoprocSet": 1.2}})
        windows.on_report(MAC, {NODE_SET: {"fwMainPct": 42}})

        assert windows.failure_is_expected(MAC, "timeout") is False

    @pytest.mark.parametrize("pct", [0, 100])
    def test_a_finished_or_unstarted_download_does_not_activate(self, pct: int) -> None:
        windows, _node = _windows()
        windows.on_writes_delivered(_twin(_sourced("operator")), {NODE_SET: {"fwMainSet": 2.0}})
        windows.on_report(MAC, {NODE_SET: {"fwMainPct": pct}})

        assert windows.failure_is_expected(MAC, "timeout") is False

    def test_a_download_seen_too_long_ago_does_not_convert(self) -> None:
        windows, _node = _windows()
        _seen_download(windows)
        windows._ota_markers[MAC]["last_pct_at"] -= 121  # past ota_pct_recency (120)

        assert windows.failure_is_expected(MAC, "timeout") is False

    def test_a_marker_past_its_ttl_is_dropped(self) -> None:
        windows, _node = _windows()
        _seen_download(windows)
        windows._ota_markers[MAC]["delivered_at"] -= 1801
        windows._ota_markers[MAC]["last_pct_at"] -= 1801  # past ota_marker_ttl (1800)

        assert windows.failure_is_expected(MAC, "timeout") is False
        assert MAC not in windows._ota_markers

    def test_an_unactivated_marker_past_its_ttl_is_dropped(self) -> None:
        windows, _node = _windows()
        windows.on_writes_delivered(_twin(_sourced("operator")), {NODE_SET: {"fwMainSet": 2.0}})
        windows._ota_markers[MAC]["delivered_at"] -= 1801

        assert windows.failure_is_expected(MAC, "timeout") is False
        assert MAC not in windows._ota_markers

    def test_a_report_without_a_marker_sets_none(self) -> None:
        windows, _node = _windows()
        windows.on_report(MAC, {NODE_SET: {"fwMainPct": 42}})

        assert MAC not in windows._ota_markers

    def test_forget_drops_the_marker_and_is_idempotent(self) -> None:
        """A node that registers has rebooted: its marker dies with it."""
        windows, _node = _windows()
        windows.forget(MAC)  # not set: must not raise
        _seen_download(windows)

        windows.forget(MAC)

        assert windows.failure_is_expected(MAC, "timeout") is False

    def test_markers_are_per_node(self) -> None:
        windows, _node = _windows()
        _seen_download(windows)
        windows.forget(OTHER)

        assert windows.failure_is_expected(OTHER, "timeout") is False
        assert windows.failure_is_expected(MAC, "timeout") is True


class TestFailureInsideAWindow:
    def test_a_failure_during_the_countdown_promotes_the_skip_to_now(self) -> None:
        """The node reset early: its window starts skipping now."""
        windows, node = _windows()
        node.mark_expected_down(time.time() + 300, "operator_reboot", skip_from_epoch=time.time() + 60)

        assert windows.failure_is_expected(MAC, "timeout") is True
        assert node.is_poll_suppressed() is True

    def test_promotion_keeps_the_original_arm_time(self) -> None:
        windows, node = _windows()
        node.mark_expected_down(time.time() + 300, "operator_reboot", skip_from_epoch=time.time() + 60)
        before = node.expected_down_status()
        assert before is not None

        windows.failure_is_expected(MAC, "timeout")

        after = node.expected_down_status()
        assert after is not None
        assert after.set_at_epoch == before.set_at_epoch

    def test_a_suppressed_window_is_left_as_it_is(self) -> None:
        windows, node = _windows()
        node.mark_expected_down(time.time() + 300, "operator_reboot", skip_from_epoch=time.time() - 1)
        status_before = node.expected_down_status()

        assert windows.failure_is_expected(MAC, "timeout") is True
        assert node.expected_down_status() is status_before  # no replacement object

    def test_the_window_wins_over_the_marker_and_leaves_it(self) -> None:
        """An operator reboot mid-install: the window answers; the marker stays for rejoin or TTL."""
        windows, node = _windows()
        _seen_download(windows)
        node.mark_expected_down(time.time() + 300, "operator_reboot", skip_from_epoch=time.time() - 1)

        assert windows.failure_is_expected(MAC, "dark") is True
        assert MAC in windows._ota_markers
        status = node.expected_down_status()
        assert status is not None
        assert status.cause == "operator_reboot"

    def test_an_expired_window_does_not_excuse_a_failure(self) -> None:
        windows, node = _windows()
        node.mark_expected_down(time.time() - 1, "operator_reboot", skip_from_epoch=time.time() - 10)

        assert windows.failure_is_expected(MAC, "timeout") is False
