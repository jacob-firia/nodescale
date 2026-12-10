# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Re-pointed characterization tests for the extracted NodeConnectivity.

Same scenarios as test_connectivity.py but instantiates NodeConnectivity directly.
Both files must pass until the gw_mesh_svc.TransportNodeProxy alias is removed.
"""

from __future__ import annotations

import pytest

from src.core.devices.connectivity import (
    DEFAULT_MAX_FAILED_POLLS,
    DEFAULT_OFFLINE_RETRY_INTERVAL_SEC,
    NodeConnectivity,
)
from src.mesh.feature_data import ConnectionStatus

pytestmark = pytest.mark.unit


@pytest.fixture
def fixed_epoch(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Drive both wall-clock (epoch) and monotonic clocks from one time stream.

    Age math runs on the monotonic clock, but every test writes
    its trajectories against epoch only. We fake both from the same list so the
    connectivity object's epoch fields and monotonic fields advance in lock-step
    — i.e. the tests express "logical seconds elapsed" without caring which
    primitive backs the duration math.
    """
    times: list[float] = [1000.0]

    def fake_time() -> float:
        return times[-1]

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
def conn() -> NodeConnectivity:
    return NodeConnectivity(mac="aa:bb:cc:dd:ee:01")


def test_init_sets_unknown_status(conn: NodeConnectivity) -> None:
    assert conn.status == ConnectionStatus.UNKNOWN


def test_init_zero_counters(conn: NodeConnectivity) -> None:
    assert conn.poll_count == 0
    assert conn.response_count == 0
    assert conn.failed_polls == 0
    assert conn.last_response_time is None
    assert conn.last_poll_attempt == 0


def test_init_records_initial_registration_time(fixed_epoch: list[float]) -> None:
    fixed_epoch.append(1234.5)
    c = NodeConnectivity("mac")
    assert c.initial_registration_time == 1234.5


def test_online_property_false_when_unknown(conn: NodeConnectivity) -> None:
    assert conn.online is False


def test_record_poll_attempt_increments_count(conn: NodeConnectivity) -> None:
    conn.record_poll_attempt()
    assert conn.poll_count == 1
    conn.record_poll_attempt()
    conn.record_poll_attempt()
    assert conn.poll_count == 3


def test_record_poll_attempt_does_not_change_status(conn: NodeConnectivity) -> None:
    conn.record_poll_attempt()
    assert conn.status == ConnectionStatus.UNKNOWN


def test_record_poll_attempt_does_not_change_last_response_time(conn: NodeConnectivity) -> None:
    conn.record_poll_attempt()
    assert conn.last_response_time is None


def test_record_successful_response_marks_online(conn: NodeConnectivity) -> None:
    conn.record_successful_response()
    assert conn.status == ConnectionStatus.ONLINE


def test_record_successful_response_increments_count(conn: NodeConnectivity) -> None:
    conn.record_successful_response()
    assert conn.response_count == 1
    conn.record_successful_response()
    assert conn.response_count == 2


def test_record_successful_response_sets_last_response_time(conn: NodeConnectivity, fixed_epoch: list[float]) -> None:
    fixed_epoch.append(2000.0)
    conn.record_successful_response()
    assert conn.last_response_time == 2000.0


def test_record_successful_response_resets_failed_polls(conn: NodeConnectivity) -> None:
    conn.failed_polls = 2
    conn.record_successful_response()
    assert conn.failed_polls == 0


def test_record_failed_poll_increments_failed_count(conn: NodeConnectivity) -> None:
    conn.record_failed_poll(max_failed_polls=3)
    assert conn.failed_polls == 1


def test_record_failed_poll_below_threshold_does_not_change_status(conn: NodeConnectivity) -> None:
    conn.status = ConnectionStatus.ONLINE
    conn.record_failed_poll(max_failed_polls=3)
    assert conn.status == ConnectionStatus.ONLINE


def test_record_failed_poll_at_threshold_marks_offline(conn: NodeConnectivity) -> None:
    conn.status = ConnectionStatus.ONLINE
    conn.record_failed_poll(max_failed_polls=3)
    conn.record_failed_poll(max_failed_polls=3)
    conn.record_failed_poll(max_failed_polls=3)
    assert conn.status == ConnectionStatus.OFFLINE
    assert conn.failed_polls == 3


def test_record_failed_poll_above_threshold_stays_offline(conn: NodeConnectivity) -> None:
    conn.status = ConnectionStatus.ONLINE
    for _ in range(5):
        conn.record_failed_poll(max_failed_polls=3)
    assert conn.status == ConnectionStatus.OFFLINE
    assert conn.failed_polls == 5


def test_record_failed_poll_uses_default_threshold(conn: NodeConnectivity) -> None:
    conn.status = ConnectionStatus.ONLINE
    for _ in range(DEFAULT_MAX_FAILED_POLLS):
        conn.record_failed_poll()
    assert conn.status == ConnectionStatus.OFFLINE


def test_record_failed_poll_updates_last_poll_attempt(conn: NodeConnectivity, fixed_epoch: list[float]) -> None:
    fixed_epoch.append(3000.0)
    conn.record_failed_poll()
    assert conn.last_poll_attempt == 3000.0


def test_mark_online_sets_status(conn: NodeConnectivity) -> None:
    conn.status = ConnectionStatus.OFFLINE
    conn.mark_online()
    assert conn.status == ConnectionStatus.ONLINE


def test_mark_online_resets_failed_polls(conn: NodeConnectivity) -> None:
    conn.failed_polls = 5
    conn.mark_online()
    assert conn.failed_polls == 0


def test_should_retry_offline_false_when_not_offline(conn: NodeConnectivity) -> None:
    conn.status = ConnectionStatus.ONLINE
    assert conn.should_retry_offline(offline_timeout=30) is False
    conn.status = ConnectionStatus.UNKNOWN
    assert conn.should_retry_offline(offline_timeout=30) is False


def test_should_retry_offline_false_before_timeout(conn: NodeConnectivity, fixed_epoch: list[float]) -> None:
    conn.status = ConnectionStatus.OFFLINE
    conn.last_poll_attempt = 5000.0
    conn.last_poll_attempt_monotonic = 5000.0
    fixed_epoch.append(5005.0)
    assert conn.should_retry_offline(offline_timeout=30) is False


def test_should_retry_offline_true_after_timeout(conn: NodeConnectivity, fixed_epoch: list[float]) -> None:
    conn.status = ConnectionStatus.OFFLINE
    conn.last_poll_attempt = 5000.0
    conn.last_poll_attempt_monotonic = 5000.0
    fixed_epoch.append(5031.0)
    assert conn.should_retry_offline(offline_timeout=30) is True


def test_should_retry_offline_uses_default_timeout(conn: NodeConnectivity, fixed_epoch: list[float]) -> None:
    conn.status = ConnectionStatus.OFFLINE
    conn.last_poll_attempt = 0.0
    conn.last_poll_attempt_monotonic = 0.0
    fixed_epoch.append(float(DEFAULT_OFFLINE_RETRY_INTERVAL_SEC) + 1)
    assert conn.should_retry_offline() is True


@pytest.mark.parametrize(
    ("status", "expected_online"),
    [
        (ConnectionStatus.UNKNOWN, False),
        (ConnectionStatus.ONLINE, True),
        (ConnectionStatus.OFFLINE, False),
    ],
)
def test_online_property(conn: NodeConnectivity, status: ConnectionStatus, expected_online: bool) -> None:
    conn.status = status
    assert conn.online is expected_online


def test_full_lifecycle_offline_recovery(conn: NodeConnectivity, fixed_epoch: list[float]) -> None:
    assert conn.status == ConnectionStatus.UNKNOWN

    fixed_epoch.append(100.0)
    conn.record_poll_attempt()
    conn.record_successful_response()
    assert conn.status == ConnectionStatus.ONLINE
    assert conn.poll_count == 1
    assert conn.response_count == 1

    for i in range(3):
        fixed_epoch.append(105.0 + i)
        conn.record_poll_attempt()
        conn.record_failed_poll(max_failed_polls=3)
    assert conn.status == ConnectionStatus.OFFLINE
    assert conn.failed_polls == 3
    assert conn.poll_count == 4

    fixed_epoch.append(110.0)
    assert conn.should_retry_offline(offline_timeout=30) is False

    fixed_epoch.append(140.0)
    assert conn.should_retry_offline(offline_timeout=30) is True

    conn.record_poll_attempt()
    conn.record_successful_response()
    assert conn.status == ConnectionStatus.ONLINE
    assert conn.failed_polls == 0
    assert conn.poll_count == 5
    assert conn.response_count == 2
