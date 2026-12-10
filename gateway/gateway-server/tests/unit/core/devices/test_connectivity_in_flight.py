# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The in-flight poll window on the connectivity state machine.

A reader outside the gateway sees only timestamps, and from timestamps alone
"this poll is overdue" and "this poll went out and the answer has not come back"
are indistinguishable. They are also the two situations that call for the most
different responses, so the state machine publishes the difference.

It is DERIVED from the attempt/resolution pair rather than stored as a flag, and
bounded by the RPC timeout. That is not a stylistic choice: the poll path has an
exit that records no verdict at all (a failure classified as an expected reboot
is swallowed whole), so a stored flag would latch true for the life of the
process on any node that reboots. Deriving it with an upper bound makes that
class of bug unrepresentable, which is what the expiry test below pins down.
"""

from __future__ import annotations

import pytest

from src.core.devices.connectivity import (
    DEFAULT_RPC_TIMEOUT_SEC,
    IN_FLIGHT_SLACK_SEC,
    NodeConnectivity,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def conn() -> NodeConnectivity:
    c = NodeConnectivity(mac="AA:BB:CC:DD:EE:11")
    c.apply_poll_schedule(
        max_failed_polls=3,
        poll_interval_sec=5,
        offline_retry_interval_sec=30,
        rpc_timeout_sec=10,
    )
    return c


def test_a_node_never_polled_has_nothing_in_flight() -> None:
    fresh = NodeConnectivity(mac="AA:BB:CC:DD:EE:12")
    assert fresh.attempt_in_flight is False
    assert fresh.attempt_deadline_at is None


def test_rpc_timeout_defaults_before_any_schedule_is_stamped() -> None:
    fresh = NodeConnectivity(mac="AA:BB:CC:DD:EE:13")
    assert fresh.rpc_timeout_sec == DEFAULT_RPC_TIMEOUT_SEC


def test_attempt_is_in_flight_once_sent(conn: NodeConnectivity) -> None:
    conn.record_poll_attempt()
    assert conn.attempt_in_flight is True


def test_deadline_is_the_attempt_plus_the_rpc_timeout(conn: NodeConnectivity) -> None:
    conn.record_poll_attempt()
    deadline = conn.attempt_deadline_at
    assert deadline is not None
    assert deadline == pytest.approx(conn.last_poll_attempt + 10, abs=0.01)


def test_a_successful_response_resolves_the_attempt(conn: NodeConnectivity) -> None:
    conn.record_poll_attempt()
    conn.record_successful_response()
    assert conn.attempt_in_flight is False
    assert conn.attempt_deadline_at is None


def test_a_failed_poll_resolves_the_attempt(conn: NodeConnectivity) -> None:
    """The failure path both closes one attempt and re-anchors the next.

    It re-stamps ``last_poll_attempt`` as it records the miss, so the attempt and
    its resolution land on the same instant. An equal pair must read as resolved
    -- reading it as in-flight would leave the UI permanently claiming a poll is
    in progress on any node that is failing every poll, which is the exact case
    where an operator most needs the display to be trustworthy.
    """
    conn.record_poll_attempt()
    conn.record_failed_poll(max_failed_polls=3)
    assert conn.attempt_in_flight is False
    assert conn.attempt_deadline_at is None


def test_each_new_attempt_reopens_the_window(conn: NodeConnectivity) -> None:
    conn.record_poll_attempt()
    conn.record_successful_response()
    assert conn.attempt_in_flight is False

    conn.record_poll_attempt()
    assert conn.attempt_in_flight is True


def test_an_attempt_that_never_gets_a_verdict_expires_on_its_own(
    conn: NodeConnectivity,
) -> None:
    """The leak case, and the reason this is derived rather than stored.

    ``poll_node`` can return without recording success or failure when it
    classifies a failure as an expected reboot. No cleanup path runs on that
    exit, so nothing will ever clear the window; it has to lapse by itself.
    """
    conn.record_poll_attempt()
    assert conn.attempt_in_flight is True

    # Age the attempt past its bound without recording any verdict.
    conn.last_poll_attempt_monotonic -= DEFAULT_RPC_TIMEOUT_SEC + IN_FLIGHT_SLACK_SEC + 1

    assert conn.attempt_in_flight is False
    assert conn.attempt_deadline_at is None


def test_the_window_survives_right_up_to_its_bound(conn: NodeConnectivity) -> None:
    conn.record_poll_attempt()
    # Just inside the bound: still legitimately waiting on the radio.
    conn.last_poll_attempt_monotonic -= DEFAULT_RPC_TIMEOUT_SEC - 1
    assert conn.attempt_in_flight is True


def test_the_bound_tracks_a_reconfigured_rpc_timeout() -> None:
    """RPC timeout is runtime-editable config, so the bound must follow it."""
    c = NodeConnectivity(mac="AA:BB:CC:DD:EE:14")
    c.apply_poll_schedule(
        max_failed_polls=3,
        poll_interval_sec=5,
        offline_retry_interval_sec=30,
        rpc_timeout_sec=30,
    )
    c.record_poll_attempt()
    # Past the default bound, but well inside the configured one.
    c.last_poll_attempt_monotonic -= DEFAULT_RPC_TIMEOUT_SEC + IN_FLIGHT_SLACK_SEC + 1
    assert c.attempt_in_flight is True
