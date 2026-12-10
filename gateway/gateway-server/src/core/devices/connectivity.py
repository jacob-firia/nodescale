# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pure connectivity state machine for a mesh node."""

from __future__ import annotations

import logging
import math
from typing import Final

from src.core.shared.clock import duration_since_monotonic, epoch, monotonic
from src.mesh.feature_data import ConnectionStatus

log = logging.getLogger(__name__)

# Default thresholds — match mesh.gw_mesh_svc constants exactly.
DEFAULT_MAX_FAILED_POLLS: Final[int] = 3
DEFAULT_OFFLINE_RETRY_INTERVAL_SEC: Final[int] = 30
DEFAULT_RPC_TIMEOUT_SEC: Final[int] = 10

# Grace added to the RPC timeout before an unresolved attempt is treated as no
# longer in flight. The attempt is stamped immediately before the request goes
# out, so the true window is bounded by the RPC timeout; the slack only absorbs
# event-loop scheduling jitter.
#
# This bound is what makes the in-flight window safe to derive. Not every poll
# records a verdict -- a failure classified as an expected reboot is swallowed
# whole and returns early -- so a stored "in flight" flag would latch on for the
# life of the process on any node that reboots. An attempt that outlives this
# window simply stops counting as in flight, with no cleanup path to forget.
IN_FLIGHT_SLACK_SEC: Final[float] = 2.0


class NodeConnectivity:
    """Pure connectivity state machine for a single mesh node.

    Owned by the domain Node aggregate. Mutated by the transport layer
    (MeshGateway) as poll attempts succeed or fail.

    Invariants:
    - poll_count >= response_count >= 0
    - failed_polls >= 0
    - status transitions: UNKNOWN -> ONLINE on first success
                          ONLINE  -> OFFLINE when failed_polls >= max
                          OFFLINE -> ONLINE on any success
    - mark_online() always resets failed_polls
    - mark_online() returns True iff the call transitioned OFFLINE -> ONLINE
    """

    __slots__ = (
        "failed_polls",
        "initial_registration_time",
        "last_attempt_resolved_monotonic",
        "last_poll_attempt",
        "last_poll_attempt_monotonic",
        "last_response_monotonic",
        "last_response_time",
        "last_sweep_attempt",
        "mac",
        "max_failed_polls",
        "measured_cycle_period_sec",
        "offline_retry_interval_sec",
        "poll_count",
        "poll_interval_sec",
        "response_count",
        "retry_due",
        "rpc_timeout_sec",
        "status",
    )

    def __init__(self, mac: str) -> None:
        """Initialise a fresh state machine for `mac`.

        `initial_registration_time` is set from the current wall clock at
        construction time (matches TransportNodeProxy behavior).

        Each duration-relevant field is a pair: ``*_time``/``*_attempt`` carry
        epoch seconds for log readability and externally observed timestamps,
        while their ``*_monotonic`` siblings carry monotonic seconds and are
        the source of truth for age math (immune to NTP backward steps).
        """
        self.mac = mac
        self.initial_registration_time: float = epoch()
        self.last_response_time: float | None = None  # epoch, log-readable
        self.last_response_monotonic: float | None = None  # monotonic, age math
        self.poll_count: int = 0
        self.response_count: int = 0
        self.status: ConnectionStatus = ConnectionStatus.UNKNOWN
        self.failed_polls: int = 0
        self.last_poll_attempt: float = 0  # epoch, log-readable
        self.last_poll_attempt_monotonic: float = 0  # monotonic, age math
        # Monotonic stamp of when the most recent attempt got its verdict
        # (response or failure). Compared against the attempt stamp to answer
        # "is a poll in flight right now" without storing a flag.
        self.last_attempt_resolved_monotonic: float = 0
        # Set when a node that is not online registers; lets the next sweep
        # retry it without waiting out the retry window, ahead of every other
        # node. Registration is its only source, so the sweep reads it as
        # "this node just announced itself". Cleared by the next attempt of
        # any kind.
        self.retry_due: bool = False
        # Poll schedule, stamped from live mesh config on every attempt so a
        # reader can say when the next poll is due without knowing the config.
        self.max_failed_polls: int = DEFAULT_MAX_FAILED_POLLS
        self.poll_interval_sec: float = 0
        self.offline_retry_interval_sec: float = DEFAULT_OFFLINE_RETRY_INTERVAL_SEC
        self.rpc_timeout_sec: float = DEFAULT_RPC_TIMEOUT_SEC
        # Epoch of the last attempt made by the periodic fleet sweep, as
        # distinct from last_poll_attempt (which also counts the out-of-band
        # poll a property write dispatches). The countdown anchors here so a
        # write cannot move it. None until the sweep has reached this node.
        self.last_sweep_attempt: float | None = None
        # Mean period of the recent poll cycles, measured by the transport and
        # stamped fleet-wide. None until the transport has an estimate. See
        # next_poll_at for why this is preferred over the configured cadence.
        self.measured_cycle_period_sec: float | None = None

    def record_poll_attempt(self, *, from_sweep: bool = False) -> None:
        """Record that a poll attempt has been made.

        Stamps `last_poll_attempt` on every attempt, not only on failures.
        Behaviour of `should_retry_offline` is unchanged (an offline node's
        attempt is always followed by a failure record that stamped the same
        pair), but the field now means what it is named.

        `from_sweep` additionally stamps `last_sweep_attempt`, and only the
        periodic fleet sweep passes it. The two stamps have to be separable
        because two loops poll: the sweep on its cadence, and an out-of-band
        poll dispatched within milliseconds of a user property write so the
        change reaches the device without waiting a cycle. Anchoring the
        countdown on every attempt would let that write reset it -- extra
        contact would read as a schedule change, which it is not.

        Called after the per-node lock and the concurrency semaphore are both
        held, so the stamp is when this node was actually reached rather than
        when the sweep queued it. That is what makes the anchor per-device: a
        node early in the sweep genuinely is contacted before a node late in
        it, and each keeps its place cycle to cycle.
        """
        self.poll_count += 1
        self.retry_due = False
        self.last_poll_attempt = epoch()
        self.last_poll_attempt_monotonic = monotonic()
        if from_sweep:
            self.last_sweep_attempt = self.last_poll_attempt

    def apply_poll_schedule(
        self,
        *,
        max_failed_polls: int,
        poll_interval_sec: float,
        offline_retry_interval_sec: float,
        rpc_timeout_sec: float = DEFAULT_RPC_TIMEOUT_SEC,
    ) -> None:
        """Stamp the live mesh cadence onto this node.

        Called by the transport each poll so the schedule travels with the
        node rather than being re-derived by every reader. Cadence is runtime
        config and can be edited while the gateway runs.
        """
        self.max_failed_polls = max_failed_polls
        self.poll_interval_sec = poll_interval_sec
        self.offline_retry_interval_sec = offline_retry_interval_sec
        self.rpc_timeout_sec = rpc_timeout_sec

    def stamp_cycle_period(self, period_sec: float | None) -> None:
        """Record the measured period between poll cycles.

        Fleet-wide by nature -- one loop polls every node, so every node
        experiences the same period -- but applied per node so a reader needs
        nothing but the node to answer "when next".

        Non-positive values are refused rather than stored: a zero or negative
        period would put the next poll at or before the last one and pin the
        countdown in the past forever.
        """
        self.measured_cycle_period_sec = period_sec if period_sec and period_sec > 0 else None

    def record_successful_response(self) -> bool:
        """Record a successful response from the node.

        Returns True iff this call transitioned status OFFLINE -> ONLINE.
        """
        self.response_count += 1
        self.last_response_time = epoch()
        self.last_response_monotonic = monotonic()
        self.last_attempt_resolved_monotonic = monotonic()
        return self.mark_online()

    def record_failed_poll(self, max_failed_polls: int = DEFAULT_MAX_FAILED_POLLS) -> bool:
        """Record a failed poll. Transition to OFFLINE if threshold reached.

        Returns True iff this call caused the status to cross from ONLINE to
        OFFLINE. UNKNOWN -> OFFLINE (never-online node failing fast) and
        already-OFFLINE repeats both return False.
        """
        self.failed_polls += 1
        self.last_poll_attempt = epoch()
        self.last_poll_attempt_monotonic = monotonic()
        # Stamped after the attempt above, never before: this method both closes
        # the attempt that just failed and re-anchors the next one, so an equal
        # pair must read as resolved rather than as a fresh poll in flight.
        self.last_attempt_resolved_monotonic = self.last_poll_attempt_monotonic
        was_online = self.status == ConnectionStatus.ONLINE
        if self.failed_polls >= max_failed_polls:
            if self.status != ConnectionStatus.OFFLINE:
                log.warning(
                    "Node %s marked OFFLINE after %d failures",
                    self.mac,
                    self.failed_polls,
                )
            self.status = ConnectionStatus.OFFLINE
        return was_online and self.status == ConnectionStatus.OFFLINE

    def mark_online(self) -> bool:
        """Force the node ONLINE and reset the failure counter.

        Returns True iff status transitioned OFFLINE -> ONLINE. UNKNOWN -> ONLINE
        (first-time discovery) and ONLINE -> ONLINE (no-op) return False.
        """
        was_offline = self.status == ConnectionStatus.OFFLINE
        self.status = ConnectionStatus.ONLINE
        self.failed_polls = 0
        return was_offline

    def should_retry_offline(self, offline_timeout: int = DEFAULT_OFFLINE_RETRY_INTERVAL_SEC) -> bool:
        """True if status is OFFLINE and `offline_timeout` seconds have elapsed.

        Uses the monotonic clock so a backward NTP step on the wall clock
        cannot make the elapsed delta negative and pin a node OFFLINE
        indefinitely.
        """
        if self.status != ConnectionStatus.OFFLINE:
            return False
        if self.retry_due:
            return True
        return duration_since_monotonic(self.last_poll_attempt_monotonic) >= offline_timeout

    def mark_retry_due(self) -> None:
        """Let the next sweep retry this node, inside its retry window.

        A node that registers is the most likely one to answer, so it should
        not wait out a window that was started by a poll sent before it
        registered, and the sweep polls it before any other node. Called on
        every registration from a node that is not online, repeats included.
        The next attempt clears it, so it buys at most one retry per sweep,
        not a new cadence.
        """
        self.retry_due = True

    @property
    def effective_poll_interval_sec(self) -> float:
        """Seconds until this node is next polled, given its current status.

        An offline node is not on the normal cadence — it is retried on the
        much slower offline-retry interval. Reading the normal interval for
        an offline node would promise a poll that is not coming.
        """
        if self.status == ConnectionStatus.OFFLINE:
            return self.offline_retry_interval_sec
        return self.measured_cycle_period_sec or self.poll_interval_sec

    @property
    def next_poll_at(self) -> float | None:
        """Epoch seconds when this node is next due to be polled.

        None until the node has been polled once, or while no cadence is
        known. Computed rather than stored so a status change (online ->
        offline) immediately re-targets it at the offline retry interval.

        The estimate is "when the sweep last reached me, plus how long a
        cycle has recently been taking". Both halves matter:

        - The anchor is the last SWEEP attempt, not the last attempt of any
          kind. A property write dispatches an out-of-band poll within
          milliseconds; that is extra contact, not a schedule change, so it
          must not move this.
        - The period is MEASURED, not the configured polling interval. The
          loop is `sleep(interval); poll_all_once()` -- strictly sequential --
          so a node is revisited every `interval + however long a sweep
          takes`. On a large mesh the sweep dominates: a mesh configured at
          20s with a 37s sweep revisits every ~57s, and reporting the 20s
          would leave the countdown at zero for most of every cycle with
          nothing to count down to.

        An offline node is retried by the same sweep, but only once its retry
        window has elapsed since its last attempt of any kind -- see
        `_next_offline_visit`.

        Falls back to the configured cadence while no period has been
        measured, which is the boot window before enough cycles have
        completed to have one.
        """
        if self.status == ConnectionStatus.OFFLINE:
            return self._next_offline_visit()
        if self.last_sweep_attempt and self.measured_cycle_period_sec:
            return self.last_sweep_attempt + self.measured_cycle_period_sec
        if not self.last_poll_attempt or not self.poll_interval_sec:
            return None
        return self.last_poll_attempt + self.poll_interval_sec

    def _next_offline_visit(self) -> float | None:
        """The first sweep visit at which this offline node will be retried.

        The sweep is the only thing that retries an offline node, and it skips
        one whose last attempt of any kind was under the retry interval ago.
        So the answer is the first visit -- last sweep visit plus whole cycle
        periods -- at or after that window ends. On a large site the next visit
        is already past the window; on a small one, several visits pass the
        node by. Counting the retry interval from the last attempt instead
        would promise a poll minutes early on a large site, and every failed
        poll outside the sweep, such as an expedited poll after a write,
        would restart the count.

        A poll outside the sweep moves the answer only when it really does
        make the sweep skip the node. Before any sweep visit there is nothing
        to count from, so the end of the retry window is the answer.

        A sweep also skips a node whose poll is still on the wire. For an
        offline node that poll ends at its deadline: had it been answered, the
        node would be online. So no visit before the deadline can retry it.
        """
        if not self.last_poll_attempt or not self.offline_retry_interval_sec:
            return None
        eligible_at = epoch() if self.retry_due else self.last_poll_attempt + self.offline_retry_interval_sec
        deadline = self.attempt_deadline_at
        if deadline is not None:
            eligible_at = max(eligible_at, deadline)
        period = self.measured_cycle_period_sec or self.poll_interval_sec
        if not self.last_sweep_attempt or not period:
            return eligible_at
        visit = self.last_sweep_attempt + period
        if visit < eligible_at:
            visit += math.ceil((eligible_at - visit) / period) * period
        return visit

    @property
    def attempt_in_flight(self) -> bool:
        """True while a poll has gone out and neither reply nor timeout has landed.

        Derived from the attempt/resolution pair rather than stored, and bounded
        by the RPC timeout so it cannot latch. From outside the gateway this is
        the difference between "the poll is late" and "the poll went out and we
        are waiting on the radio" -- indistinguishable to a reader that only
        sees timestamps, and the two states an operator most needs told apart.
        """
        if not self.last_poll_attempt_monotonic:
            return False
        if self.last_attempt_resolved_monotonic >= self.last_poll_attempt_monotonic:
            return False
        return duration_since_monotonic(self.last_poll_attempt_monotonic) <= (
            self.rpc_timeout_sec + IN_FLIGHT_SLACK_SEC
        )

    @property
    def attempt_deadline_at(self) -> float | None:
        """Epoch seconds by which the in-flight attempt must produce a verdict.

        None when nothing is in flight. Lets a reader show a bounded wait rather
        than an open-ended one: the gateway is not stuck, it is spending the RPC
        timeout finding out whether this poll was missed.
        """
        if not self.attempt_in_flight:
            return None
        return self.last_poll_attempt + self.rpc_timeout_sec

    @property
    def online(self) -> bool:
        """Backward-compatibility shim: True iff status is ONLINE."""
        return self.status == ConnectionStatus.ONLINE
