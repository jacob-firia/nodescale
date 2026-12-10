# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for FgetPayloadMonitor."""

from unittest.mock import MagicMock

import pytest

from src.core.devices.use_cases.services.fget_payload_monitor import (
    ALERT_THRESHOLD_BYTES,
    FIRMWARE_BUFFER_BYTES,
    WARN_THRESHOLD_BYTES,
    WINDOW_SEC,
    FgetPayloadMonitor,
)
from src.core.observability.severity import Severity
from src.infrastructure.errors.error_store import ErrorStore


@pytest.fixture
def error_store():
    return MagicMock(spec=ErrorStore)


@pytest.fixture
def monitor(error_store):
    return FgetPayloadMonitor(error_store=error_store)


def test_fresh_monitor_empty_stats(monitor):
    stats = monitor.stats()
    assert stats["max_observed_payload_per_node"] == []
    assert stats["firmware_buffer_bytes"] == FIRMWARE_BUFFER_BYTES


def test_below_threshold_no_record(monitor):
    monitor.on_payload_decoded("node1", 100)
    monitor._error_store.record.assert_not_called()


def test_crossing_80pct_emits_low_record(monitor):
    monitor.on_payload_decoded("node1", WARN_THRESHOLD_BYTES + 1)
    monitor._error_store.record.assert_called_once()
    rec = monitor._error_store.record.call_args[0][0]
    assert rec.severity == Severity.LOW
    assert rec.error_code == "fget_payload_growing"


def test_crossing_95pct_emits_medium_record(monitor):
    monitor.on_payload_decoded("node1", ALERT_THRESHOLD_BYTES + 1)
    monitor._error_store.record.assert_called_once()
    rec = monitor._error_store.record.call_args[0][0]
    assert rec.severity == Severity.MEDIUM
    assert rec.error_code == "fget_payload_near_limit"


def test_max_tracking_uses_maximum_observation(monitor):
    monitor.on_payload_decoded("node1", 100)
    monitor.on_payload_decoded("node1", 500)
    monitor.on_payload_decoded("node1", 200)
    stats = monitor.stats()
    assert stats["max_observed_payload_per_node"][0]["bytes"] == 500


def test_no_reemission_for_same_threshold_state(monitor):
    monitor.on_payload_decoded("node1", WARN_THRESHOLD_BYTES + 1)
    monitor.on_payload_decoded("node1", WARN_THRESHOLD_BYTES + 5)
    # Still in "warn" state — no second emission.
    assert monitor._error_store.record.call_count == 1


def test_alert_emitted_when_upgrading_from_warn(monitor):
    monitor.on_payload_decoded("node1", WARN_THRESHOLD_BYTES + 1)  # warn
    monitor.on_payload_decoded("node1", ALERT_THRESHOLD_BYTES + 1)  # alert
    assert monitor._error_store.record.call_count == 2


def test_24h_staleness_resets_max(monitor):
    monitor.on_payload_decoded("node1", WARN_THRESHOLD_BYTES + 1)
    # Backdate the observation time past the window.
    old_bytes, old_ts = monitor._observations["node1"]
    monitor._observations["node1"] = (old_bytes, old_ts - WINDOW_SEC - 1)
    # Fresh observation below threshold should replace old max.
    monitor._error_store.reset_mock()
    monitor.on_payload_decoded("node1", 100)
    monitor._error_store.record.assert_not_called()
