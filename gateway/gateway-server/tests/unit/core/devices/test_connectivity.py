# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Characterization tests for the connectivity state machine.

These tests run against TransportNodeProxy in mesh.gw_mesh_svc;
test_connectivity_extracted.py runs the same scenarios against
src.core.devices.connectivity.NodeConnectivity. Both must pass identically.
"""

from __future__ import annotations

import pytest

from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import TransportNodeProxy
from src.mesh.mesh_sweep import MAX_FAILED_POLLS, OFFLINE_RETRY_INTERVAL_SEC

pytestmark = pytest.mark.unit


@pytest.fixture
def fixed_epoch(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Replace clock.epoch (and its monotonic sibling) with a list-driven fake.

    Append values to advance time. The fake returns the LAST appended value on
    every call, so multiple reads in one logical step share the same timestamp.

    Both ``epoch`` and ``monotonic`` are driven from the same list — age math
    (``should_retry_offline``) reads the monotonic field, while
    log-readable fields read epoch. Faking both from one stream lets the tests
    keep expressing "logical seconds elapsed" with a single ``append``.
    """
    times: list[float] = [1000.0]

    def fake_time() -> float:
        return times[-1]

    monkeypatch.setattr("src.mesh.gateway.epoch", fake_time)
    monkeypatch.setattr("src.core.devices.connectivity.epoch", fake_time)
    monkeypatch.setattr("src.core.devices.connectivity.monotonic", fake_time)
    monkeypatch.setattr(
        "src.core.devices.connectivity.duration_since_monotonic",
        lambda t0: max(0.0, fake_time() - t0),
    )
    monkeypatch.setattr("src.core.shared.clock.epoch", fake_time)
    monkeypatch.setattr("src.core.shared.clock.monotonic", fake_time)
    return times


@pytest.fixture
def twin() -> TransportNodeProxy:
    """A freshly-registered TransportNodeProxy instance."""
    from src.core.devices.use_cases.property_sync_manager import PropertySyncManager

    mgr = PropertySyncManager(device_id="aa:bb:cc:dd:ee:01")
    return TransportNodeProxy(node_mac="aa:bb:cc:dd:ee:01", node_uri="coap://[fd00::1]", sync_manager=mgr)


# ---------------------------------------------------------------------------
# Initial state
# ---------------------------------------------------------------------------


def test_init_sets_unknown_status(twin: TransportNodeProxy) -> None:
    assert twin.status == ConnectionStatus.UNKNOWN


def test_init_zero_counters(twin: TransportNodeProxy) -> None:
    assert twin.poll_count == 0
    assert twin.response_count == 0
    assert twin.failed_polls == 0
    assert twin.last_response_time is None
    assert twin.last_poll_attempt == 0


def test_init_records_initial_registration_time(fixed_epoch: list[float]) -> None:
    from src.core.devices.use_cases.property_sync_manager import PropertySyncManager

    fixed_epoch.append(1234.5)
    t = TransportNodeProxy("mac", "uri", sync_manager=PropertySyncManager(device_id="mac"))
    assert t.initial_registration_time == 1234.5


def test_online_property_false_when_unknown(twin: TransportNodeProxy) -> None:
    assert twin.online is False


# ---------------------------------------------------------------------------
# record_poll_attempt
# ---------------------------------------------------------------------------


def test_record_poll_attempt_increments_count(twin: TransportNodeProxy) -> None:
    twin.record_poll_attempt()
    assert twin.poll_count == 1
    twin.record_poll_attempt()
    twin.record_poll_attempt()
    assert twin.poll_count == 3


def test_record_poll_attempt_does_not_change_status(twin: TransportNodeProxy) -> None:
    twin.record_poll_attempt()
    assert twin.status == ConnectionStatus.UNKNOWN


def test_record_poll_attempt_does_not_change_last_response_time(twin: TransportNodeProxy) -> None:
    twin.record_poll_attempt()
    assert twin.last_response_time is None


# ---------------------------------------------------------------------------
# record_successful_response
# ---------------------------------------------------------------------------


def test_record_successful_response_marks_online(twin: TransportNodeProxy) -> None:
    twin.record_successful_response()
    assert twin.status == ConnectionStatus.ONLINE


def test_record_successful_response_increments_count(twin: TransportNodeProxy) -> None:
    twin.record_successful_response()
    assert twin.response_count == 1
    twin.record_successful_response()
    assert twin.response_count == 2


def test_record_successful_response_sets_last_response_time(twin: TransportNodeProxy, fixed_epoch: list[float]) -> None:
    fixed_epoch.append(2000.0)
    twin.record_successful_response()
    assert twin.last_response_time == 2000.0


def test_record_successful_response_resets_failed_polls(twin: TransportNodeProxy) -> None:
    twin.failed_polls = 2
    twin.record_successful_response()
    assert twin.failed_polls == 0


# ---------------------------------------------------------------------------
# record_failed_poll
# ---------------------------------------------------------------------------


def test_record_failed_poll_increments_failed_count(twin: TransportNodeProxy) -> None:
    twin.record_failed_poll(max_failed_polls=3)
    assert twin.failed_polls == 1


def test_record_failed_poll_below_threshold_does_not_change_status(twin: TransportNodeProxy) -> None:
    twin.status = ConnectionStatus.ONLINE
    twin.record_failed_poll(max_failed_polls=3)
    assert twin.status == ConnectionStatus.ONLINE


def test_record_failed_poll_at_threshold_marks_offline(twin: TransportNodeProxy) -> None:
    twin.status = ConnectionStatus.ONLINE
    twin.record_failed_poll(max_failed_polls=3)
    twin.record_failed_poll(max_failed_polls=3)
    twin.record_failed_poll(max_failed_polls=3)
    assert twin.status == ConnectionStatus.OFFLINE
    assert twin.failed_polls == 3


def test_record_failed_poll_above_threshold_stays_offline(twin: TransportNodeProxy) -> None:
    twin.status = ConnectionStatus.ONLINE
    for _ in range(5):
        twin.record_failed_poll(max_failed_polls=3)
    assert twin.status == ConnectionStatus.OFFLINE
    assert twin.failed_polls == 5


def test_record_failed_poll_uses_default_threshold(twin: TransportNodeProxy) -> None:
    twin.status = ConnectionStatus.ONLINE
    for _ in range(MAX_FAILED_POLLS):
        twin.record_failed_poll()
    assert twin.status == ConnectionStatus.OFFLINE


def test_record_failed_poll_updates_last_poll_attempt(twin: TransportNodeProxy, fixed_epoch: list[float]) -> None:
    fixed_epoch.append(3000.0)
    twin.record_failed_poll()
    assert twin.last_poll_attempt == 3000.0


# ---------------------------------------------------------------------------
# mark_online
# ---------------------------------------------------------------------------


def test_mark_online_sets_status(twin: TransportNodeProxy) -> None:
    twin.status = ConnectionStatus.OFFLINE
    twin.mark_online()
    assert twin.status == ConnectionStatus.ONLINE


def test_mark_online_resets_failed_polls(twin: TransportNodeProxy) -> None:
    twin.failed_polls = 5
    twin.mark_online()
    assert twin.failed_polls == 0


def test_mark_online_returns_true_when_transitioning_from_offline(twin: TransportNodeProxy) -> None:
    twin.status = ConnectionStatus.OFFLINE
    assert twin._connectivity.mark_online() is True


def test_mark_online_returns_false_when_already_online(twin: TransportNodeProxy) -> None:
    twin.status = ConnectionStatus.ONLINE
    assert twin._connectivity.mark_online() is False


def test_mark_online_returns_false_when_was_unknown(twin: TransportNodeProxy) -> None:
    """UNKNOWN -> ONLINE is first-time discovery, not a transition."""
    assert twin.status == ConnectionStatus.UNKNOWN
    assert twin._connectivity.mark_online() is False


# ---------------------------------------------------------------------------
# should_retry_offline
# ---------------------------------------------------------------------------


def test_should_retry_offline_false_when_not_offline(twin: TransportNodeProxy) -> None:
    twin.status = ConnectionStatus.ONLINE
    assert twin.should_retry_offline(offline_timeout=30) is False
    twin.status = ConnectionStatus.UNKNOWN
    assert twin.should_retry_offline(offline_timeout=30) is False


def test_should_retry_offline_false_before_timeout(twin: TransportNodeProxy, fixed_epoch: list[float]) -> None:
    twin.status = ConnectionStatus.OFFLINE
    fixed_epoch.append(5000.0)
    twin.last_poll_attempt = 5000.0
    twin.last_poll_attempt_monotonic = 5000.0
    fixed_epoch.append(5005.0)
    assert twin.should_retry_offline(offline_timeout=30) is False


def test_should_retry_offline_true_after_timeout(twin: TransportNodeProxy, fixed_epoch: list[float]) -> None:
    twin.status = ConnectionStatus.OFFLINE
    twin.last_poll_attempt = 5000.0
    twin.last_poll_attempt_monotonic = 5000.0
    fixed_epoch.append(5031.0)
    assert twin.should_retry_offline(offline_timeout=30) is True


def test_should_retry_offline_uses_default_timeout(twin: TransportNodeProxy, fixed_epoch: list[float]) -> None:
    twin.status = ConnectionStatus.OFFLINE
    twin.last_poll_attempt = 0.0
    twin.last_poll_attempt_monotonic = 0.0
    fixed_epoch.append(float(OFFLINE_RETRY_INTERVAL_SEC) + 1)
    assert twin.should_retry_offline() is True


# ---------------------------------------------------------------------------
# Online property — backward compatibility
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "expected_online"),
    [
        (ConnectionStatus.UNKNOWN, False),
        (ConnectionStatus.ONLINE, True),
        (ConnectionStatus.OFFLINE, False),
    ],
)
def test_online_property(twin: TransportNodeProxy, status: ConnectionStatus, expected_online: bool) -> None:
    twin.status = status
    assert twin.online is expected_online


# ---------------------------------------------------------------------------
# Full lifecycle integration
# ---------------------------------------------------------------------------


def test_full_lifecycle_offline_recovery(twin: TransportNodeProxy, fixed_epoch: list[float]) -> None:
    assert twin.status == ConnectionStatus.UNKNOWN

    fixed_epoch.append(100.0)
    twin.record_poll_attempt()
    twin.record_successful_response()
    assert twin.status == ConnectionStatus.ONLINE
    assert twin.poll_count == 1
    assert twin.response_count == 1

    for i in range(3):
        fixed_epoch.append(105.0 + i)
        twin.record_poll_attempt()
        twin.record_failed_poll(max_failed_polls=3)
    assert twin.status == ConnectionStatus.OFFLINE
    assert twin.failed_polls == 3
    assert twin.poll_count == 4

    fixed_epoch.append(110.0)
    assert twin.should_retry_offline(offline_timeout=30) is False

    fixed_epoch.append(140.0)
    assert twin.should_retry_offline(offline_timeout=30) is True

    twin.record_poll_attempt()
    twin.record_successful_response()
    assert twin.status == ConnectionStatus.ONLINE
    assert twin.failed_polls == 0
    assert twin.poll_count == 5
    assert twin.response_count == 2


# ---------------------------------------------------------------------------
# record_successful_response return value
# ---------------------------------------------------------------------------


def test_record_successful_response_returns_true_when_was_offline(twin: TransportNodeProxy) -> None:
    twin.status = ConnectionStatus.OFFLINE
    assert twin._connectivity.record_successful_response() is True


def test_record_successful_response_returns_false_when_already_online(twin: TransportNodeProxy) -> None:
    twin.status = ConnectionStatus.ONLINE
    assert twin._connectivity.record_successful_response() is False


def test_record_successful_response_returns_false_when_was_unknown(twin: TransportNodeProxy) -> None:
    """First successful poll from UNKNOWN is discovery, not an ONLINE<->OFFLINE transition."""
    assert twin.status == ConnectionStatus.UNKNOWN
    assert twin._connectivity.record_successful_response() is False


# ---------------------------------------------------------------------------
# record_failed_poll return value
# ---------------------------------------------------------------------------


def test_record_failed_poll_returns_true_when_crossing_threshold_from_online(twin: TransportNodeProxy) -> None:
    twin.status = ConnectionStatus.ONLINE
    assert twin._connectivity.record_failed_poll(max_failed_polls=3) is False  # 1 < 3
    assert twin._connectivity.record_failed_poll(max_failed_polls=3) is False  # 2 < 3
    # Third failure crosses threshold AND status was ONLINE, so returns True.
    assert twin._connectivity.record_failed_poll(max_failed_polls=3) is True


def test_record_failed_poll_returns_false_when_already_offline(twin: TransportNodeProxy) -> None:
    twin.status = ConnectionStatus.OFFLINE
    # Crossing the threshold when already OFFLINE is not a transition.
    assert twin._connectivity.record_failed_poll(max_failed_polls=1) is False


def test_record_failed_poll_returns_false_when_was_unknown(twin: TransportNodeProxy) -> None:
    """UNKNOWN -> OFFLINE is NOT a transition — there was no prior ONLINE state."""
    assert twin.status == ConnectionStatus.UNKNOWN
    # With max=1, the first failure transitions status to OFFLINE, but was_online
    # is False so the return value is False.
    assert twin._connectivity.record_failed_poll(max_failed_polls=1) is False
    assert twin.status == ConnectionStatus.OFFLINE


def test_record_failed_poll_returns_false_below_threshold(twin: TransportNodeProxy) -> None:
    """Below threshold: status unchanged, returns False."""
    twin.status = ConnectionStatus.ONLINE
    assert twin._connectivity.record_failed_poll(max_failed_polls=3) is False
    assert twin.status == ConnectionStatus.ONLINE
