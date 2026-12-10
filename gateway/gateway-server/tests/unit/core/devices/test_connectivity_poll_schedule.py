# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Poll-schedule facts on the connectivity state machine.

The freshness widget colours on MISSED POLLS rather than a wall-clock age, and
counts down to the next poll. Both need facts the state machine already had but
never published: how many misses are tolerated, and when the next poll is due.

The due time is deliberately a property rather than a stored stamp — a node that
goes offline moves to a much slower retry cadence, and a countdown computed at
poll time would keep promising a poll on the fast cadence that is not coming.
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
def conn() -> NodeConnectivity:
    c = NodeConnectivity(mac="AA:BB:CC:DD:EE:01")
    c.apply_poll_schedule(
        max_failed_polls=3,
        poll_interval_sec=5,
        offline_retry_interval_sec=30,
    )
    return c


def test_defaults_before_any_schedule_is_stamped() -> None:
    fresh = NodeConnectivity(mac="AA:BB:CC:DD:EE:02")
    assert fresh.max_failed_polls == DEFAULT_MAX_FAILED_POLLS
    assert fresh.offline_retry_interval_sec == DEFAULT_OFFLINE_RETRY_INTERVAL_SEC
    # No cadence and no poll yet -> nothing to promise.
    assert fresh.next_poll_at is None


def test_next_poll_at_is_none_until_the_node_has_been_polled(conn: NodeConnectivity) -> None:
    assert conn.next_poll_at is None


def test_record_poll_attempt_stamps_the_attempt_time(conn: NodeConnectivity) -> None:
    """The field is named last_poll_attempt; it must move on every attempt.

    Before poll-schedule freshness, only failures stamped it, so a perfectly healthy node
    reported an attempt time of 0 forever — no anchor for a countdown.
    """
    assert conn.last_poll_attempt == 0
    conn.record_poll_attempt()
    assert conn.last_poll_attempt > 0
    assert conn.last_poll_attempt_monotonic > 0


def test_online_node_counts_down_on_the_normal_cadence(conn: NodeConnectivity) -> None:
    conn.record_poll_attempt()
    conn.record_successful_response()
    assert conn.status is ConnectionStatus.ONLINE
    assert conn.effective_poll_interval_sec == 5
    assert conn.next_poll_at == pytest.approx(conn.last_poll_attempt + 5)


def test_offline_node_counts_down_on_the_slower_retry_cadence(conn: NodeConnectivity) -> None:
    """An offline node is not on the 5 s loop — promising one would lie."""
    conn.record_poll_attempt()
    for _ in range(3):
        conn.record_failed_poll(max_failed_polls=3)
    assert conn.status is ConnectionStatus.OFFLINE
    assert conn.effective_poll_interval_sec == 30
    assert conn.next_poll_at == pytest.approx(conn.last_poll_attempt + 30)


def test_recovery_returns_the_node_to_the_normal_cadence(conn: NodeConnectivity) -> None:
    conn.record_poll_attempt()
    for _ in range(3):
        conn.record_failed_poll(max_failed_polls=3)
    assert conn.effective_poll_interval_sec == 30

    conn.record_poll_attempt()
    conn.record_successful_response()
    assert conn.effective_poll_interval_sec == 5
    assert conn.failed_polls == 0


def test_apply_poll_schedule_tracks_runtime_config_edits(conn: NodeConnectivity) -> None:
    """Cadence is editable while the gateway runs; the node must follow it."""
    conn.record_poll_attempt()
    assert conn.next_poll_at == pytest.approx(conn.last_poll_attempt + 5)

    conn.apply_poll_schedule(
        max_failed_polls=5,
        poll_interval_sec=60,
        offline_retry_interval_sec=120,
    )
    assert conn.max_failed_polls == 5
    assert conn.next_poll_at == pytest.approx(conn.last_poll_attempt + 60)


def test_zero_cadence_promises_nothing(conn: NodeConnectivity) -> None:
    """A gateway that has never stamped a cadence must not imply 'due now'."""
    conn.apply_poll_schedule(
        max_failed_polls=3,
        poll_interval_sec=0,
        offline_retry_interval_sec=0,
    )
    conn.record_poll_attempt()
    assert conn.next_poll_at is None


def test_a_poll_attempt_does_not_reset_an_offline_node_s_retry_clock(conn: NodeConnectivity) -> None:
    """record_poll_attempt stamps the same pair that
    record_failed_poll does. The offline retry gate reads that pair, so this
    pins that an attempt alone does not reset an offline node's retry clock
    ahead of its failure record."""
    conn.record_poll_attempt()
    for _ in range(3):
        conn.record_failed_poll(max_failed_polls=3)
    assert conn.status is ConnectionStatus.OFFLINE
    # Just failed -> not yet due for a retry.
    assert conn.should_retry_offline(offline_timeout=30) is False
    # A node that has never gone offline is never "due".
    fresh = NodeConnectivity(mac="AA:BB:CC:DD:EE:03")
    fresh.record_poll_attempt()
    assert fresh.should_retry_offline(offline_timeout=0) is False
