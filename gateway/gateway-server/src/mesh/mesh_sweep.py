# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""One mesh's polling: its tuning, its poll cycles, and the health counted over its nodes.

A gateway runs a mesh per radio (``border_router.radios``), and each is polled
on its own: its own interval, timeouts and concurrency, because a Thread mesh
one to three hops deep and a Wi-SUN one ten hops deep want different ones. What
a cycle measures is that mesh's too. Its nodes not answering, or having no
route, says something about that mesh only; there is no fleet-wide figure to
hide one mesh's outage behind another's health.

``MeshGateway`` holds one ``MeshSweep`` per mesh and drives the sweeps; the
sockets, the node registry and the CoAP context it keeps are shared by every
mesh, because the gateway has one CoAP socket for all of them.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from src.core.observability.error_record import ErrorRecord
from src.core.observability.severity import Severity
from src.core.shared.clock import duration_since_monotonic, epoch, monotonic
from src.core.shared.ring_buffer.ring_buffer import RingBuffer
from src.infrastructure.errors.error_store import get_error_store
from src.mesh.coap_rpc import WISUN_TIMING, MeshTiming
from src.mesh.feature_data import ConnectionStatus

if TYPE_CHECKING:
    from collections.abc import Callable

log = logging.getLogger(__name__)

POLLING_INTERVAL_SEC = 5
# How often the mesh's discovery advertisement goes out. It carries the status
# word too, so a changed word is sent at once on every mesh whatever this says.
ADVERTISEMENT_INTERVAL_SEC = 10
# Slots, not rate: a poll holds one for its whole exchange, so the sweep's
# period is (nodes x mean exchange time) / this. A lost frame dominates that
# time: a node's exchange waits out its own RTO before the retransmit (see
# ``coap_rpc.NodeRto``), and a probe (offline, unmeasured, fget) waits 30-45 s on Wi-SUN. On a fixed 30-45 s
# budget, 20 slots hold a large mesh's sweep near 80 s; per-node RTOs shorten it, which
# raises the offered load — watch the per-attempt loss rate before raising this.
MAX_CONCURRENT_POLLS = 20
MAX_FAILED_POLLS = 3  # Mark node offline after this many failures
OFFLINE_RETRY_INTERVAL_SEC = 30  # Retry offline nodes after this delay
FGET_MAX_RETRIES = 3  # Consecutive fget failures before entering cooldown
FGET_COOLDOWN_SEC = 300  # Duration of fget cooldown window (seconds)
RPC_TIMEOUT_SEC = 10  # Timeout for individual RPC calls

#: The id of the mesh a gateway built with no list of meshes runs
#: (``DEFAULT_MESH_ROUTE``): its sub-GHz radio's.
DEFAULT_MESH_ID = "subghz"


def default_tuning() -> dict[str, Any]:
    """Each mesh's polling knobs, before the gateway's settings are applied."""
    return {
        "polling_interval": POLLING_INTERVAL_SEC,
        "advertisement_interval": ADVERTISEMENT_INTERVAL_SEC,
        "offline_timeout": OFFLINE_RETRY_INTERVAL_SEC,
        "rpc_timeout": RPC_TIMEOUT_SEC,
        "max_failed_polls": MAX_FAILED_POLLS,
        "fget_max_retries": FGET_MAX_RETRIES,
        "fget_cooldown_sec": FGET_COOLDOWN_SEC,
        "max_concurrent_polls": MAX_CONCURRENT_POLLS,
    }


#: The config keys a mesh tunes for itself. Every other key is the gateway's.
MESH_TUNING_KEYS: frozenset[str] = frozenset(default_tuning())


@dataclass(frozen=True)
class MeshRoute:
    """What the gateway needs to know about a mesh to poll it and advertise on it.

    Attributes:
        id: The mesh's id, its radio's (``border_router.radios.RadioId``).
        technology: ``wisun`` or ``thread``.
        timing: How long its CoAP exchanges may take, as its border router
            declares (``Capabilities.timing``).
        interface: The host interface the mesh is reached through. The
            advertisement leaves by it (``IPV6_MULTICAST_IF``), and a node's
            mesh is the one whose interface carries its prefix. ``None`` for
            an in-memory mesh, which has no interface.
        advertise_source: The address the advertisement is sent from, or
            ``None`` to let the kernel choose.
    """

    id: str
    technology: str
    timing: MeshTiming
    interface: str | None = None
    advertise_source: str | None = None

    def send_kwargs(self) -> dict[str, str]:
        """The pinned parts of the route, as ``UDP6RPC.send_rpc`` takes them."""
        kwargs: dict[str, str] = {}
        if self.interface:
            kwargs["interface"] = self.interface
        if self.advertise_source:
            kwargs["source"] = self.advertise_source
        return kwargs


#: The mesh a gateway built with no list of meshes runs: one Wi-SUN mesh on
#: the sub-GHz radio, as a single-radio gateway's is.
DEFAULT_MESH_ROUTE = MeshRoute(id=DEFAULT_MESH_ID, technology="wisun", timing=WISUN_TIMING)


# Poll cycles retained in memory: 24 hours at the default 5-second interval.
# A record is five small values, so the ring costs single-digit megabytes for a
# fleet of about 100 nodes. A slower configured interval buys proportionally more
# history rather than less, which is the harmless direction.
POLL_CYCLE_HISTORY_CAPACITY = 17_280

# How many recent cycle periods the next-poll estimate averages over. A sliding
# window rather than a lifetime average: the period tracks fleet size and mesh
# health, both of which move over a gateway's uptime, and an average drags the
# old shape forward forever.
CYCLE_PERIOD_WINDOW = 3

# Bootstrap estimate, per registered node, used until the window can be filled.
# Deliberately coarse -- it only has to be better than the configured interval
# (which ignores sweep duration entirely) for the handful of cycles it takes to
# measure the real thing.
BOOTSTRAP_SEC_PER_NODE = 2.0


def mean_recent_cycle_period(cycle_timestamps: list[float], node_count: int) -> float | None:
    """Mean of the last few cycle periods, or a size-based estimate.

    Takes the completion timestamps of recent poll cycles; the periods are the
    gaps between them, so N timestamps yield N-1 periods.

    Non-positive gaps are dropped rather than averaged. The timestamps are wall
    clock (they are also read by operators in diagnostics), so an NTP step back
    can produce a gap that never elapsed.

    A cycle in which every polled node sat inside an expected-reboot window
    records no timestamp at all -- the counters have no evidence to add, so the
    stamp is skipped along with them. Such a gap therefore reads as one long
    period rather than two normal ones, and pulls the mean up until it leaves
    the window. That is left alone deliberately: it takes a fleet-wide reboot
    to happen, the poll schedule really is disrupted while one is underway, a
    high estimate is the safe direction to be wrong in, and the alternative is
    to make the ring stamp cycles it has nothing to say about, which its other
    reader (fleet trend counts) would then have to defend against.

    Below a full window this returns ``node_count * BOOTSTRAP_SEC_PER_NODE``
    rather than averaging the one or two periods available, because the early
    cycles of a gateway's life are the least representative it will ever have:
    the mesh is still forming, nodes are still registering, and the first sweep
    walks a fleet that grows underneath it. Returns None when there is nothing
    to go on at all -- no usable history and no registered nodes -- leaving the
    caller on its configured-cadence fallback.
    """
    measured = measured_recent_cycle_period(cycle_timestamps)
    if measured is None:
        estimate = node_count * BOOTSTRAP_SEC_PER_NODE
        return estimate if estimate > 0 else None
    return measured


def measured_recent_cycle_period(cycle_timestamps: list[float]) -> float | None:
    """Mean of the last ``CYCLE_PERIOD_WINDOW`` cycle periods; None until that many are measured.

    The period an operator reads as the poll cycle: the pause between cycles
    plus the sweep itself. No estimate stands in for it.
    """
    periods = [newer - older for older, newer in pairwise(cycle_timestamps) if newer - older > 0]
    window = periods[-CYCLE_PERIOD_WINDOW:]
    if len(window) < CYCLE_PERIOD_WINDOW:
        return None
    return sum(window) / len(window)


@dataclass(frozen=True)
class PollCycle:
    """How the current poll cycle is going, read while it is going.

    ``replies`` and ``targets`` are the same two numbers the cycle's history
    entry will record when it finishes, taken through the same tally -- so a
    reader watching the count fill sees it land on the value that is kept.

    ``targets`` excludes nodes inside an expected-reboot window. They are still
    polled, but their silence is not evidence, and counting them would make a
    firmware update look like an outage.

    ``completed_replies``/``completed_targets`` are the *last finished* cycle
    instead, and they exist because the two numbers answer different questions.
    A count filling from zero is progress; it is not a measurement of the fleet
    until the sweep ends. Anything that grades the fleet -- a colour, a
    threshold, an alarm -- has to read the finished cycle, or it reports a
    healthy site as failing for as long as the sweep takes to get past the
    threshold, every cycle, forever.

    ``in_progress`` says which of those regimes the counts are in right now:
    True while a sweep is walking the fleet and ``replies`` is still filling,
    False between sweeps when the tally is frozen. A reader cannot infer this
    from the numbers -- a cycle that ended at 6/9 and a sweep sitting at 6/9
    are the same two integers.
    """

    started_at: float | None
    next_cycle_at: float | None
    replies: int
    targets: int
    completed_replies: int
    completed_targets: int
    period_sec: float | None
    in_progress: bool


@dataclass(frozen=True)
class MeshReport:
    """One mesh's health, as its own poll cycles and nodes measure it.

    Nothing here is summed or graded across meshes: a gateway reports one of
    these per mesh, and a reader grades each by itself.

    Attributes:
        mesh: The mesh's id, its radio's.
        technology: ``wisun`` or ``thread``.
        node_macs: The registered nodes on this mesh.
        online: How many of them are online.
        polling_interval: Seconds this mesh pauses between poll cycles.
        last_cycle_at: When its last poll cycle ended (epoch); ``None`` before the first.
        stall_cycles: Consecutive cycles in which no counted node answered.
        stall_seconds: How long since a node on this mesh last answered, while
            ``stall_cycles`` is at least 1; else ``None``.
        no_route_since: When the gateway lost its route to this mesh (epoch),
            ``None`` while it has one.
        poll_success_pct: The share of this mesh's polls that were answered,
            over its nodes' lifetimes here; ``None`` before any poll.
        last_response_at: When a node on this mesh last answered (epoch).
        tx_wedged: Whether this mesh's border router has stopped transmitting;
            ``None`` with no detector to say.
        cycle: Its poll cycle, read now.
        cycle_period: Mean seconds from one cycle's end to the next's, over
            the last ``CYCLE_PERIOD_WINDOW`` cycles; ``None`` until measured.
    """

    mesh: str
    technology: str
    node_macs: tuple[str, ...]
    online: int
    polling_interval: float
    last_cycle_at: float | None
    stall_cycles: int
    stall_seconds: float | None
    no_route_since: float | None
    poll_success_pct: float | None
    last_response_at: float | None
    tx_wedged: bool | None
    cycle: PollCycle
    cycle_period: float | None = None

    @property
    def registered(self) -> int:
        return len(self.node_macs)


class MeshSweep:
    """One mesh's poll cycles and the health they measure.

    Args:
        route: Which mesh, and how to reach it.
        tuning: Its polling knobs (``MESH_TUNING_KEYS``); missing keys take
            ``default_tuning()``.
    """

    def __init__(self, route: MeshRoute, tuning: dict[str, Any] | None = None) -> None:
        self.route = route
        # How long its CoAP exchanges may take: a node's RTO bounds and a
        # probe's wait (``coap_rpc.MeshTiming``).
        self.timing: MeshTiming = route.timing
        self._tuning = default_tuning()
        if tuning:
            self._tuning.update({k: v for k, v in tuning.items() if k in MESH_TUNING_KEYS})
        self.poll_semaphore = asyncio.Semaphore(self._tuning["max_concurrent_polls"])

        # Consecutive cycles in which no counted node answered. Health, not a
        # remedy: the TX-wedge detector reads it as its stalled input and the
        # status surfaces report it, but nothing resets on it.
        self.consecutive_all_timeout_cycles = 0
        self.last_success_monotonic: float = monotonic()

        # No route to the mesh: every counted node polled in a cycle failed with
        # ENETUNREACH or EHOSTUNREACH. The host has lost its path to this mesh
        # (its interface down, the prefix unrouted, the border router gone),
        # which no socket rebuild fixes, so the gateway reports it instead of
        # acting on it. ``cycle_no_route`` holds, per MAC, whether this cycle's
        # failure for that node was a no-route one.
        self.no_route_to_mesh = False
        self.no_route_to_mesh_since: float | None = None
        self.cycle_no_route: dict[str, bool] = {}

        # Per-cycle poll outcomes, oldest first, sourced from the response-count
        # delta: what the nodes returned, not what a wrapper believed about a
        # call that did not raise.
        self.poll_cycle_history: RingBuffer[dict[str, Any]] = RingBuffer(POLL_CYCLE_HISTORY_CAPACITY)

        # The cycle in progress, readable while it runs, and the last finished
        # one's tally, which survives the next sweep starting so a grading
        # reader always has a completed measurement.
        self.cycle_started_at: float | None = None
        self.cycle_pre_counts: dict[str, int] = {}
        self.cycle_nodes: list[Any] = []
        self.cycle_final: tuple[int, int] | None = None
        self.cycle_complete = False
        # Monotonic time this mesh's last advertisement went out. The multicast
        # FOTA sender holds its fragments briefly after each one on the mesh it
        # sends on: they share the broadcast dwell, and the advertisement is
        # one of every node's two comms-loss clocks.
        self.last_advertisement_at: float | None = None
        # While this mesh's advertisement cannot be sent (its interface gone
        # with its radio service): when the first failure was, and how many
        # since. Only the first and the recovery are logged.
        self.advertisement_failing_since: float | None = None
        self.advertisement_failures = 0
        # When the last poll cycle ended (epoch).
        self.last_poll_cycle_time: float | None = None

    @property
    def id(self) -> str:
        return self.route.id

    @property
    def tuning(self) -> dict[str, Any]:
        """This mesh's polling knobs (a copy)."""
        return dict(self._tuning)

    def update_tuning(self, new: dict[str, Any]) -> None:
        """Apply the tuning keys of ``new``; the rest are not this mesh's. Takes effect next cycle."""
        mine = {k: v for k, v in new.items() if k in MESH_TUNING_KEYS}
        if not mine:
            return
        self._tuning.update(mine)
        if "max_concurrent_polls" in mine:
            # Polls in flight keep the slots they hold; the next sweep queues
            # on the new count.
            self.poll_semaphore = asyncio.Semaphore(self._tuning["max_concurrent_polls"])
        log.info("Mesh %s tuning updated: %s", self.id, mine)

    def begin_cycle(self, nodes: list[Any]) -> dict[str, int]:
        """Open a cycle over ``nodes``; returns the response counts it is measured from."""
        pre_counts = {n.mac: n.response_count for n in nodes}
        # Assigned before the first poll goes out, so a reader that arrives
        # mid-sweep sees this cycle rather than the last. ``cycle_final`` stays:
        # it is the previous cycle's result and readable while this one runs.
        self.cycle_started_at = epoch()
        self.cycle_pre_counts = pre_counts
        self.cycle_nodes = nodes
        self.cycle_complete = False
        self.cycle_no_route = {}
        return pre_counts

    @staticmethod
    def tally(
        nodes: list[Any], pre_counts: dict[str, int], is_suppressed: Callable[[str], bool]
    ) -> tuple[int, int, int]:
        """Count a cycle's replies: ``(replied, counted, suppressed)``.

        A node replied if its response count is above where the cycle found
        it. This is the *only* definition of "responded this cycle": the
        history entry and the live read both call it, so the number an
        operator watches climbing and the number recorded cannot disagree. A
        node inside an expected-reboot window is polled but left out of both
        halves, since its silence is not evidence.
        """
        counted = [n for n in nodes if not is_suppressed(n.mac)]
        replied = sum(1 for n in counted if n.response_count > pre_counts.get(n.mac, 0))
        return replied, len(counted), len(nodes) - len(counted)

    def end_cycle(self, nodes: list[Any], pre_counts: dict[str, int], is_suppressed: Callable[[str], bool]) -> int:
        """Close a cycle: record it, and update the stall count and the no-route state.

        An all-suppressed cycle is "no evidence", neither success nor stall,
        and leaves the counter unchanged. Returns the number of nodes that
        answered.
        """
        successes, total, suppressed = self.tally(nodes, pre_counts, is_suppressed)
        timeouts = total - successes

        # Freeze what this cycle measured, so an expedited poll's out-of-band
        # reply is not credited backwards to a cycle already recorded.
        self.cycle_final = (successes, total)
        self.cycle_complete = True

        if total == 0:
            log.debug("📊 [%s] Poll cycle: all %d node(s) suppressed (expected reboots)", self.id, len(nodes))
            return 0

        self.poll_cycle_history.append(
            {"ts": epoch(), "polled": total, "successes": successes, "timeouts": timeouts, "suppressed": suppressed}
        )
        self._update_no_route(nodes, successes, is_suppressed)

        if successes > 0:
            self.consecutive_all_timeout_cycles = 0
            self.last_success_monotonic = monotonic()
            log.info("📊 [%s] Poll cycle: %d/%d success, %d timeout", self.id, successes, total, timeouts)
        else:
            self.consecutive_all_timeout_cycles += 1
            log.warning(
                "📊 [%s] Poll cycle: %d/%d timeout (%d suppressed) (stall cycle %d)",
                self.id,
                timeouts,
                total,
                suppressed,
                self.consecutive_all_timeout_cycles,
            )
        return successes

    def _update_no_route(self, nodes: list[Any], successes: int, is_suppressed: Callable[[str], bool]) -> None:
        """Enter or clear ``no_route_to_mesh`` from this cycle's failures.

        Entered when no counted node answered and every one of them failed
        with no route. Cleared by a success, or by any counted node failing
        some other way, since a timeout or a refusal means the packet left. A
        node whose poll has not finished this cycle is evidence of neither, so
        a cycle of no-route failures plus stragglers leaves the state as it was.
        """
        outcomes = [self.cycle_no_route.get(n.mac) for n in nodes if not is_suppressed(n.mac)]
        if successes > 0 or False in outcomes:
            if self.no_route_to_mesh:
                held = epoch() - (self.no_route_to_mesh_since or epoch())
                log.info("✅ [%s] Route to the mesh is back after %.0fs", self.id, held)
            self.no_route_to_mesh = False
            self.no_route_to_mesh_since = None
            return
        if not outcomes or not all(outcomes) or self.no_route_to_mesh:
            return

        self.no_route_to_mesh = True
        self.no_route_to_mesh_since = epoch()
        log.error(
            "🛑 [%s] No route to the mesh: all %d node(s) polled this cycle failed with ENETUNREACH/EHOSTUNREACH",
            self.id,
            len(outcomes),
        )
        error_store = get_error_store()
        if error_store is not None:
            error_store.record(
                ErrorRecord(
                    timestamp=self.no_route_to_mesh_since,
                    error_code="no_route_to_mesh",
                    severity=Severity.HIGH,
                    component="mesh.transport",
                    message=(
                        f"Every node polled on the {self.id} mesh ({len(outcomes)}) failed with no route; "
                        "the gateway has lost its path to that mesh"
                    ),
                    context={"mesh": self.id, "polled_nodes": len(outcomes)},
                )
            )

    def measured_cycle_period(self, node_count: int) -> float | None:
        """Mean period of recent cycles: the configured interval plus the sweep's own duration."""
        recent = self.poll_cycle_history.get_all()[-(CYCLE_PERIOD_WINDOW + 1) :]
        return mean_recent_cycle_period([entry["ts"] for entry in recent], node_count)

    def measured_only_cycle_period(self) -> float | None:
        """Mean period of recent cycles, measured; None until a full window is."""
        recent = self.poll_cycle_history.get_all()[-(CYCLE_PERIOD_WINDOW + 1) :]
        period = measured_recent_cycle_period([entry["ts"] for entry in recent])
        return round(period, 1) if period is not None else None

    def poll_status(self, node_count: int, is_suppressed: Callable[[str], bool]) -> PollCycle:
        """How many have answered this cycle, and when the next begins.

        Between sweeps these describe the cycle that just finished, which is
        what a countdown counts from. The prediction is ``started_at +
        measured period``, ``None`` until a period is known.
        """
        period = self.measured_cycle_period(node_count)
        started_at = self.cycle_started_at
        if self.cycle_complete and self.cycle_final is not None:
            replies, targets = self.cycle_final
        else:
            replies, targets, _suppressed = self.tally(self.cycle_nodes, self.cycle_pre_counts, is_suppressed)
        completed_replies, completed_targets = self.cycle_final or (0, 0)
        return PollCycle(
            started_at=started_at,
            next_cycle_at=(started_at + period) if (started_at is not None and period is not None) else None,
            replies=replies,
            targets=targets,
            completed_replies=completed_replies,
            completed_targets=completed_targets,
            period_sec=period,
            in_progress=started_at is not None and not self.cycle_complete,
        )

    def report(self, nodes: list[Any], is_suppressed: Callable[[str], bool], tx_wedged: bool | None) -> MeshReport:
        """This mesh's health now, measured over ``nodes``, its registered nodes."""
        polls = sum(n.poll_count for n in nodes)
        responses = sum(n.response_count for n in nodes)
        answered = [n.last_response_time for n in nodes if n.last_response_time]
        stalled = self.consecutive_all_timeout_cycles >= 1
        return MeshReport(
            mesh=self.id,
            technology=self.route.technology,
            node_macs=tuple(n.mac for n in nodes),
            online=sum(1 for n in nodes if n.status == ConnectionStatus.ONLINE),
            polling_interval=float(self._tuning["polling_interval"]),
            last_cycle_at=self.last_poll_cycle_time,
            stall_cycles=self.consecutive_all_timeout_cycles,
            stall_seconds=round(duration_since_monotonic(self.last_success_monotonic), 1) if stalled else None,
            no_route_since=self.no_route_to_mesh_since if self.no_route_to_mesh else None,
            poll_success_pct=round(responses / polls * 100, 1) if polls else None,
            last_response_at=max(answered, default=None),
            tx_wedged=tx_wedged,
            cycle=self.poll_status(len(nodes), is_suppressed),
            cycle_period=self.measured_only_cycle_period(),
        )
