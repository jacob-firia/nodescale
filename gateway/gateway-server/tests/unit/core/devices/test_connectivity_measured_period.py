# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""next_poll_at estimates this node's next visit from a measured cycle period.

Two facts drive the estimate, and both are easy to get wrong.

The period is MEASURED, not configured. The poll loop is
`sleep(interval); poll_all_once()` -- strictly sequential -- so a node is
revisited every `interval + sweep duration`. Reading the configured interval on
a large mesh promises a poll far sooner than one is coming: a mesh set to 20s
whose sweep takes 37s revisits every ~57s, and the countdown would spend two
thirds of every cycle at zero with nothing left to count.

The anchor is the last SWEEP attempt, not the last attempt of any kind. A user
property write dispatches an out-of-band poll within milliseconds so the change
reaches the device without waiting a cycle; that attempt is extra contact, not a
reschedule, and anchoring on it would let a write reset the operator's countdown.

The companion file test_connectivity_poll_schedule.py covers the configured
fallback, which is the boot window before any period has been measured.
"""

from __future__ import annotations

import pytest

from src.core.devices.connectivity import NodeConnectivity
from src.mesh.feature_data import ConnectionStatus

pytestmark = pytest.mark.unit

PERIOD = 57.0


@pytest.fixture
def conn() -> NodeConnectivity:
    c = NodeConnectivity(mac="AA:BB:CC:DD:EE:01")
    c.apply_poll_schedule(
        max_failed_polls=3,
        poll_interval_sec=20,
        offline_retry_interval_sec=30,
    )
    return c


def _swept(c: NodeConnectivity) -> None:
    """One sweep visit that got an answer."""
    c.record_poll_attempt(from_sweep=True)
    c.record_successful_response()


def _take_offline(c: NodeConnectivity) -> None:
    c.record_poll_attempt(from_sweep=True)
    for _ in range(3):
        c.record_failed_poll(max_failed_polls=3)


# --- the measured period is what the countdown targets -------------------------


def test_the_estimate_is_the_sweep_anchor_plus_the_measured_period(conn: NodeConnectivity) -> None:
    conn.stamp_cycle_period(PERIOD)
    _swept(conn)
    assert conn.next_poll_at == pytest.approx(conn.last_sweep_attempt + PERIOD)


def test_the_configured_interval_does_not_reach_the_estimate(conn: NodeConnectivity) -> None:
    """In one assertion: 20s configured, 57s real, and 20 must not win.

    Asserted as a gap rather than an inequality against the configured target:
    the anchors are epoch seconds, and approx's default relative tolerance at
    that magnitude is wider than the 37s difference being tested for.
    """
    conn.stamp_cycle_period(PERIOD)
    _swept(conn)
    assert conn.next_poll_at - conn.last_poll_attempt == pytest.approx(PERIOD)


def test_a_new_period_retargets_an_already_online_node(conn: NodeConnectivity) -> None:
    """Fleet size and mesh health move the period; the estimate follows."""
    conn.stamp_cycle_period(PERIOD)
    _swept(conn)
    anchor = conn.last_sweep_attempt

    conn.stamp_cycle_period(90.0)
    assert conn.next_poll_at == pytest.approx(anchor + 90.0)


@pytest.mark.parametrize("bad", [0.0, -5.0, None])
def test_a_non_positive_period_is_refused(conn: NodeConnectivity, bad: float | None) -> None:
    """A zero or backwards period would target the past and pin the countdown there."""
    conn.stamp_cycle_period(bad)
    _swept(conn)
    assert conn.measured_cycle_period_sec is None
    assert conn.next_poll_at == pytest.approx(conn.last_poll_attempt + 20)


# --- the anchor is the sweep, not any attempt ---------------------------------


def test_an_out_of_band_poll_does_not_move_the_countdown(conn: NodeConnectivity) -> None:
    """The load-bearing test, carried over: a property write must not reset it.

    Setting a property dispatches an expedited poll through the same poll path
    as the sweep. It stamps an attempt -- deliberately, since freshness and the
    in-flight window both need real attempts recorded -- but not a sweep visit.
    """
    conn.stamp_cycle_period(PERIOD)
    _swept(conn)
    before = conn.next_poll_at

    # Exactly what the expedited path does: attempt, then a verdict.
    conn.record_poll_attempt()
    conn.record_successful_response()

    assert conn.next_poll_at == before


def test_a_failed_out_of_band_poll_also_leaves_the_countdown_alone(conn: NodeConnectivity) -> None:
    """A write to a flaky node still counts the miss -- silence is real signal.

    Only the schedule is protected; the miss ladder is not, because a poll that
    got no answer is evidence regardless of what dispatched it.
    """
    conn.stamp_cycle_period(PERIOD)
    _swept(conn)
    before = conn.next_poll_at

    conn.record_poll_attempt()
    conn.record_failed_poll(max_failed_polls=3)

    assert conn.failed_polls == 1  # the miss is counted
    assert conn.next_poll_at == before  # the schedule is not moved


def test_the_next_sweep_visit_advances_the_countdown(conn: NodeConnectivity) -> None:
    """Re-anchoring on the sweep is the only way the estimate moves forward."""
    conn.stamp_cycle_period(PERIOD)
    _swept(conn)
    first = conn.next_poll_at

    conn.last_sweep_attempt = conn.last_sweep_attempt + PERIOD  # the next cycle arrives
    assert conn.next_poll_at == pytest.approx(first + PERIOD)


# --- per-device, not fleet-shared ---------------------------------------------


def test_nodes_visited_at_different_points_report_different_targets() -> None:
    """The inverse of the sweep-clock behaviour this replaces.

    A sweep pushes ~100 nodes through a bounded number of concurrent slots, so
    a node early in the ordering is genuinely contacted before one late in it --
    and keeps that place cycle to cycle. Handing them all one shared target was
    the fleet-clock defect: it answered "when does the sweep depart", not "when
    do I get polled".
    """
    nodes = []
    for i in range(3):
        c = NodeConnectivity(mac=f"AA:BB:CC:DD:EE:1{i}")
        c.apply_poll_schedule(
            max_failed_polls=3,
            poll_interval_sec=20,
            offline_retry_interval_sec=30,
        )
        c.stamp_cycle_period(PERIOD)
        c.record_poll_attempt(from_sweep=True)
        # Stagger the visits the way a semaphore-limited sweep does.
        c.last_sweep_attempt += i * 3
        c.record_successful_response()
        nodes.append(c)

    targets = [n.next_poll_at for n in nodes]
    assert len(set(targets)) == 3
    assert targets == sorted(targets)


# --- fallback while no period has been measured -------------------------------


def test_without_a_period_the_configured_cadence_still_answers(conn: NodeConnectivity) -> None:
    """The boot window: not enough cycles have completed to measure one."""
    assert conn.measured_cycle_period_sec is None
    _swept(conn)
    assert conn.next_poll_at == pytest.approx(conn.last_poll_attempt + 20)


def test_a_period_cannot_promise_a_poll_to_a_node_never_swept(conn: NodeConnectivity) -> None:
    """None-until-first-poll is unchanged: a period is not an anchor."""
    conn.stamp_cycle_period(PERIOD)
    assert conn.next_poll_at is None


def test_an_expedited_only_node_falls_back_rather_than_guessing(conn: NodeConnectivity) -> None:
    """Registered and written to, but the sweep has not reached it yet.

    There is no sweep anchor to add the period to, so the configured cadence is
    the best available answer -- not the period against an attempt the sweep
    never made.
    """
    conn.stamp_cycle_period(PERIOD)
    conn.record_poll_attempt()
    conn.record_successful_response()
    assert conn.last_sweep_attempt is None
    assert conn.next_poll_at == pytest.approx(conn.last_poll_attempt + 20)


def test_a_node_with_neither_period_nor_cadence_has_no_answer() -> None:
    fresh = NodeConnectivity(mac="AA:BB:CC:DD:EE:09")
    fresh.record_poll_attempt(from_sweep=True)
    assert fresh.poll_interval_sec == 0
    assert fresh.next_poll_at is None


# --- offline nodes ------------------------------------------------------------


def _offline_at(c: NodeConnectivity, *, swept: float | None, attempted: float) -> None:
    """An OFFLINE node whose last sweep visit and last attempt of any kind are given."""
    c.status = ConnectionStatus.OFFLINE
    c.last_sweep_attempt = swept
    c.last_poll_attempt = attempted


def test_offline_node_counts_to_its_next_sweep_visit(conn: NodeConnectivity) -> None:
    """The sweep is what retries an offline node, so the countdown targets it.

    Counting 30 s from the last attempt would promise a retry that on a large
    site comes minutes later: the number would run far negative, and every
    failed attempt would start it again at 30 s.
    """
    conn.stamp_cycle_period(PERIOD)
    _offline_at(conn, swept=1000.0, attempted=1000.0)

    assert conn.next_poll_at == pytest.approx(1000.0 + PERIOD)


def test_an_out_of_band_poll_the_sweep_still_visits_after_does_not_move_it(conn: NodeConnectivity) -> None:
    """Extra contact is not a schedule change while the sweep will still come."""
    conn.stamp_cycle_period(PERIOD)
    _offline_at(conn, swept=1000.0, attempted=1010.0)

    assert conn.next_poll_at == pytest.approx(1000.0 + PERIOD)


def test_an_out_of_band_poll_just_before_the_visit_moves_it_a_whole_period(conn: NodeConnectivity) -> None:
    """The sweep skips an offline node attempted under 30 s ago.

    An out-of-band poll at 1050 makes the node ineligible until 1080, so the visit
    at 1057 passes it by and the next one, at 1114, is the real answer.
    """
    conn.stamp_cycle_period(PERIOD)
    _offline_at(conn, swept=1000.0, attempted=1050.0)

    assert conn.next_poll_at == pytest.approx(1000.0 + 2 * PERIOD)


def test_a_short_cycle_waits_out_the_retry_interval(conn: NodeConnectivity) -> None:
    """On a small site the sweep comes round faster than the retry window.

    Visits at 1006, 1012 and 1018 skip the node; 1030 is the first one past
    the 30 s window, so that is the next poll.
    """
    conn.stamp_cycle_period(6.0)
    _offline_at(conn, swept=1000.0, attempted=1000.0)

    assert conn.next_poll_at == pytest.approx(1030.0)


def test_an_offline_node_never_swept_counts_the_retry_interval(conn: NodeConnectivity) -> None:
    """Before any sweep visit there is no visit to count to; the retry gate answers."""
    conn.stamp_cycle_period(PERIOD)
    _offline_at(conn, swept=None, attempted=1000.0)

    assert conn.next_poll_at == pytest.approx(1030.0)


def test_a_node_due_after_registering_counts_to_the_next_visit(conn: NodeConnectivity) -> None:
    """A registration makes an offline node due on the next sweep visit.

    The sweep has just tried it, so its retry window runs 30 s and on a 6 s
    cycle four visits would pass it by. The registration lifts the window, so
    the next visit, 6 s on, is the answer.
    """
    conn.stamp_cycle_period(6.0)
    conn.status = ConnectionStatus.OFFLINE
    conn.record_poll_attempt(from_sweep=True)
    start = conn.last_poll_attempt
    conn.last_attempt_resolved_monotonic = conn.last_poll_attempt_monotonic

    conn.mark_retry_due()

    assert conn.next_poll_at is not None
    assert conn.next_poll_at - start == pytest.approx(6.0)


def test_a_poll_still_waiting_on_its_reply_holds_the_node_until_its_deadline(conn: NodeConnectivity) -> None:
    """A sweep skips a node whose poll is still on the wire.

    Here the retry window ends 30 s after the attempt, but the attempt waits up
    to 45 s for its reply, and the visits at 1030, 1036 and 1042 all find it
    still running. An offline node that answers goes online, so while it stays
    offline its poll ends at the deadline: the first visit after 1045 is the
    real answer.
    """
    conn.apply_poll_schedule(
        max_failed_polls=3,
        poll_interval_sec=20,
        offline_retry_interval_sec=30,
        rpc_timeout_sec=45.0,
    )
    conn.stamp_cycle_period(6.0)
    conn.status = ConnectionStatus.OFFLINE
    conn.record_poll_attempt(from_sweep=True)
    assert conn.attempt_in_flight
    start = conn.last_poll_attempt

    assert conn.next_poll_at is not None
    assert conn.next_poll_at - start == pytest.approx(48.0)


def test_recovery_puts_the_node_back_on_the_cycle_period(conn: NodeConnectivity) -> None:
    conn.stamp_cycle_period(PERIOD)
    _take_offline(conn)
    assert conn.status is ConnectionStatus.OFFLINE

    conn.record_successful_response()
    assert conn.status is ConnectionStatus.ONLINE
    assert conn.next_poll_at == pytest.approx(conn.last_sweep_attempt + PERIOD)
