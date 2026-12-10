# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Generic mesh gateway services for IoT node management."""

from __future__ import annotations

__all__ = ["ConnectionStatus", "sleep"]

import asyncio
import contextlib
import errno as _errno
import logging
import math
import secrets
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional, cast

from src.core.observability.error_record import ErrorRecord
from src.core.observability.severity import Severity
from src.core.shared.clock import duration_since_monotonic, epoch, monotonic, sleep
from src.infrastructure.errors.error_store import get_error_store
from src.infrastructure.errors.throttled_recorder import ThrottledRecorder
from src.mesh.ack_protocol import build_poll_args, strip_report_seq
from src.mesh.broadcast_status import NullBroadcastStatusProvider
from src.mesh.codec import decode_inbound_partial, encode_outbound, node_schema
from src.mesh.device_links import DeviceLinks, registration_ids
from src.mesh.feature_data import ConnectionStatus
from src.mesh.features_desc import NODE_SET, get_registry
from src.mesh.learned_sets import node_app_state
from src.mesh.mesh_sweep import (
    DEFAULT_MESH_ID,
    DEFAULT_MESH_ROUTE,
    MESH_TUNING_KEYS,
    MeshReport,
    MeshRoute,
    MeshSweep,
    PollCycle,
)
from src.mesh.node_log_reader import NodeLogReader, strip_log_seq
from src.mesh.node_proxy import TransportNodeProxy
from src.mesh.node_stuck_monitor import NodeStuckMonitor
from src.mesh.observability_decorators import track_poll_performance
from src.mesh.recvq_watchdog import RecvqGrowthProbe, RecvqStallDetector, read_udp6_recvq_bytes
from src.mesh.transport_errors import NO_ROUTE_ERRNOS, stuck_transport_errno
from src.mesh.transport_health import CoapTransportSnapshot, StuckNode
from src.mesh.wire import ADVERTISE_PORT, ALL_NODES, COAP_PORT

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine, Iterable, Mapping, Sequence

    from src.core.devices.exceptions import MeshNodeRpcError
    from src.core.devices.ports import (
        ExpectedDownPort,
        NodeStatusChangeObserver,
        PollIngestPort,
        RegistrationObserver,
    )
    from src.core.devices.use_cases.on_demand_read_queue import DrainedTargets
    from src.mesh import CoAPTrafficLogger, PerformanceMonitor, TimeJumpDetector
    from src.mesh.border_router.contract import RoutedNode
    from src.mesh.broadcast_status import BroadcastStatusProvider
    from src.mesh.coap_rpc import MeshTiming
    from src.mesh.feature_encoder import FeatureSet
    from src.mesh.learned_sets import LearnedSetsSource

log = logging.getLogger(__name__)

# The window every node draws its registration delay from, the advertisement's
# fourth element. Fielded firmware schedules one delayed send per advertisement
# and never cancels a pending one, from a 16-slot delayed-event pool, so this
# must never exceed the advertisement interval: it stays 5.
ADVERTISEMENT_RESPONSE_WINDOW_SEC = 5
# The spread the gateway sizes to the mesh, the advertisement's fifth element.
# Fielded firmware ignores it (its reader skips trailing items); updated
# firmware holds at most one pending registration and draws its delay from
# [0, spread) instead of the window. What it bounds is the rate at which
# registrations reach the border router: every node that is not online is
# expected to register after each advertisement, and on a large mesh with all
# of them inside 5 s that is a storm toward one radio. So the spread is the
# time those nodes need at REGISTRATION_RATE_PER_SEC, never under the 5 s
# window (a lone rebooted node on a healthy mesh registers as fast as it did)
# and never over REGISTRATION_SPREAD_MAX_SEC (a node still registers within
# two minutes). It is counted per mesh, per advertisement. The first
# advertisement after a gateway restart goes out before the routing-graph seed
# fills the registry, so it counts no nodes and cannot be spread.
REGISTRATION_RATE_PER_SEC = 2
REGISTRATION_SPREAD_MAX_SEC = 120
# A node whose registrations go unanswered sends one per advertisement; this
# is how often the log says so for each node.
REPEAT_REGISTRATION_LOG_INTERVAL_SEC = 60
# How long the advertising loop waits on a gateway with no mesh before looking
# again for a changed status word.
ADVERTISEMENT_IDLE_SEC = 10
# A sweep waits for its polls, but not for its stragglers: a poll that has been
# on the wire longer than one probe frame waits has outlasted every exchange that
# answers without a retransmit, and a failing node's retry tail (up to 4.5 x a
# 30 s RTO, twice) would otherwise set every node's cadence. The poll finishes
# in the background, counted as unanswered in the sweep that launched it, and
# later sweeps skip the node until it does.
SWEEP_STRAGGLER_MARGIN_SEC = 5.0
SWEEP_WAIT_STEP_SEC = 1.0

# The expected-down windows' timing (ExpectedDownWindows reads these settings).
REBOOT_LATCH_SLACK_SEC = 1  # firmware latches rebootTmo on its 1 s sys-mon tick
OTA_PCT_RECENCY_SEC = 120  # marker converts a failure only if fwMainPct was seen this recently
OTA_MARKER_TTL_SEC = 1800  # delivered-OTA marker expires without download evidence
COERCION_FAILURE_RECORD_INTERVAL_SEC = 300  # one ErrorStore record per (node, prop) per window
INGEST_FAILURE_RECORD_INTERVAL_SEC = 300  # one ErrorStore record per node per window
# Keys each error-record throttle remembers. The registration throttles are keyed
# by sender address, which anyone on the network chooses, so each table is capped.
ERROR_RECORD_THROTTLE_MAX_KEYS = 4096
COAP_SERVICE_UNAVAILABLE = (5 << 5) | 3  # 5.03: the node is busy and is to be asked again shortly
BUSY_RETRY_INTERVAL_SEC = 1.0  # a busy node is asked again this soon,
BUSY_RETRY_WINDOW_SEC = 3.0  # for this long, before the poll ends refused

# UDP6 listener watchdog constants. The watchdog probes the UDP6RPC every
# UDP6_WATCHDOG_INTERVAL_SEC seconds and restarts the listener when the
# inner protocol's ``connection_lost`` flagged it dead -- the kernel-side
# death the caller would otherwise never observe. Registration recency is
# deliberately NOT a health signal: nodes register once per
# advertisement-hash (net_mon.c) and stay silent thereafter, so a quiet
# socket is the healthy steady state.
# MIN_RESTART_INTERVAL_SEC debounces back-to-back restarts so a
# pathological listener cannot consume the loop.
UDP6_WATCHDOG_INTERVAL_SEC = 30
UDP6_WATCHDOG_MIN_RESTART_INTERVAL_SEC = 300

# CoAP receive-queue watchdog (see src/mesh/recvq_watchdog.py). A dead socket
# reader shows as a monotonically filling kernel receive queue, which climbs
# until it pegs at the socket's SO_RCVBUF; a healthy reader drains
# bursts within milliseconds, so two consecutive above-threshold non-shrinking
# samples cannot occur in normal operation. The threshold sits ~10x above any
# healthy transient and ~10x below the buffer peg.
RECVQ_WATCHDOG_INTERVAL_SEC = 5
RECVQ_STALL_THRESHOLD_BYTES = 16384
# The watchdog's own fire-rate limit. It bounds the worst case where a reset
# never re-establishes the reader: one reset per interval, each loudly recorded.
RECVQ_MIN_FIRE_INTERVAL_SEC = 60

# Fast post-ICMP reader check. A single node's ICMPv6 port-unreachable can
# kill the shared socket reader for the whole fleet
# (see src/mesh/_aiocoap_patches.py::_patched_datagram_errqueue_received). The
# aiocoap patch removes that defect; this check is the belt-and-suspenders for
# the day it regresses or a new variant appears, and it bounds the worst case
# at ~15 s instead of the recvq watchdog's ~60 s.
#
# It cannot reuse the watchdog's absolute threshold: the measured ramp is
# ~320-450 B/s, so 10 s after the error the queue holds 3-4 KB and 16 KB is
# still a minute away. It uses growth instead, plus the corroborating fact
# that no node has answered since the error.
RECVQ_FAST_CHECK_DELAY_SEC = 8.0
RECVQ_FAST_CHECK_SPACING_SEC = 2.0


def registration_spread_sec(not_online: int) -> int:
    """The registration spread, in seconds, for a mesh with ``not_online`` nodes expected to register."""
    return min(
        max(math.ceil(not_online / REGISTRATION_RATE_PER_SEC), ADVERTISEMENT_RESPONSE_WINDOW_SEC),
        REGISTRATION_SPREAD_MAX_SEC,
    )


def project_drained_values(
    decoded: dict,
    ondemand_targets: dict[int, list[int]] | None,
) -> dict[str, dict]:
    """Project a decoded poll payload down to only the force-read targets
    drained this cycle, keyed by human feature/property name.

    ``decoded`` is the string-keyed ``decode_inbound_partial`` output;
    ``ondemand_targets`` is the wire-ready ``{feature_key: [prop_key, ...]}``
    that was drained for this poll. Returns ``{}`` when nothing was drained,
    so the caller can guard the INFO log against normal (non-force-read) polls.
    """
    if not ondemand_targets:
        return {}
    registry = get_registry()
    out: dict[str, dict] = {}
    for fkey, pkeys in ondemand_targets.items():
        fname = registry.get_feature_name(fkey)
        feature = decoded.get(fname)
        if not feature:
            continue
        wanted = {}
        for pkey in pkeys:
            pname = registry.get_name(fname, pkey)
            if pname in feature:
                wanted[pname] = feature[pname]
        if wanted:
            out[fname] = wanted
    return out


def _log_escaped_poll_error(task: asyncio.Task[Any]) -> None:
    """Done-callback for a sweep poll: poll_node handles its own failures, so anything here is a bug."""
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        log.error("Sweep poll raised", exc_info=exc)


@dataclass(frozen=True, slots=True)
class _PollRequest:
    """One poll as built for the wire, and what its accounting reads back."""

    verb: str  # "get", or "fget" for a full read
    args: Any  # the RPC arguments (build_poll_args)
    rpc_timeout: float  # the configured budget, a floor the transport raises
    attempt_timeout: float  # the deadline actually in force
    probe: bool  # an offline node: one frame and the long wait
    max_failed_polls: int
    pending_data: dict[str, Any]  # the desired writes this poll carries
    drained_read: DrainedTargets | None  # the force-read batch it carries
    ondemand_targets: dict[int, list[int]] | None


class MeshGateway:
    """Mesh gateway logic for handling node registrations and polling data."""

    @staticmethod
    def _default_config() -> dict[str, Any]:
        """The gateway's own settings; each mesh's polling knobs are its ``MeshSweep``'s."""
        return {
            # CoAP receive-queue watchdog (reader-death detection)
            "recvq_watchdog_interval": RECVQ_WATCHDOG_INTERVAL_SEC,
            "recvq_stall_threshold_bytes": RECVQ_STALL_THRESHOLD_BYTES,
            "recvq_min_fire_interval": RECVQ_MIN_FIRE_INTERVAL_SEC,
            # Fast one-shot reader check armed by any stuck-transport errno
            "recvq_fast_check_delay": RECVQ_FAST_CHECK_DELAY_SEC,
            "recvq_fast_check_spacing": RECVQ_FAST_CHECK_SPACING_SEC,
            # The expected-down windows' timing (seconds), read by the
            # devices context's rules (ExpectedDownWindows)
            "reboot_rejoin_window": 180,  # after rebootTmo elapses: extra time for Wi-SUN rejoin
            "ota_download_and_reboot": 240,  # TFTP fetch + reboot + rejoin total
            "reboot_latch_slack": REBOOT_LATCH_SLACK_SEC,
            "ota_pct_recency": OTA_PCT_RECENCY_SEC,
            "ota_marker_ttl": OTA_MARKER_TTL_SEC,
            # Burst-classifier threshold (seconds)
            "node_stuck_threshold_sec": 60,
            # Fail-open backstop for the advertise gate. After this many seconds
            # the recurring-advert loop proceeds even if the gate's holder never
            # signalled ready (a hung start). Non-critical: the happy path signals
            # in well under a second, and the provider was seeded with the last
            # word broadcast, so proceeding early is safe. Overridable via
            # mesh_config for tests.
            "advertise_ready_timeout_sec": 60,
        }

    def __init__(
        self,
        rpc: Any,
        udp_rpc: Any,
        multicast_address: Optional[str] = None,
        traffic_logger: Optional[CoAPTrafficLogger] = None,
        performance_monitor: Optional[PerformanceMonitor] = None,
        mesh_config: Optional[dict[str, Any]] = None,
        time_jump_detector: Optional[TimeJumpDetector] = None,
        sync_manager_factory: Optional[Any] = None,
        on_demand_read_queue: Optional[Any] = None,
        node_stuck_monitor: Optional[NodeStuckMonitor] = None,
        broadcast_status_provider: Optional[BroadcastStatusProvider] = None,
        meshes: Sequence[MeshRoute] | None = None,
        mesh_of: Callable[[str], str | None] | None = None,
        links: DeviceLinks | None = None,
        *,
        strict_ids: bool = False,
        accepts_source: Callable[[tuple[Any, ...]], bool] | None = None,
    ) -> None:
        """Initialize the mesh gateway.

        Args:
            rpc: CoAP RPC instance (or mock with same methods)
            udp_rpc: UDP6 RPC instance (or mock with same methods)
            multicast_address: Optional address for multicasting (e.g., "[ff02::1]:2112")
            traffic_logger: Optional CoAP traffic logger
            performance_monitor: Optional performance metrics monitor
            mesh_config: Optional dict of settings. The ``MESH_TUNING_KEYS``
                (polling_interval, advertisement_interval, offline_timeout,
                rpc_timeout, max_failed_polls, ...) go to every mesh; the rest
                (the watchdogs' knobs, ...) are the gateway's.
            time_jump_detector: Optional detector for wall clock jumps (NTP corrections)
            sync_manager_factory: Optional callable(node_mac, node_status_ref) -> sync_manager.
                When provided, newly registered nodes use the factory-created sync manager
                instead of creating their own PropertySyncManager.
            on_demand_read_queue: Optional OnDemandReadQueue. When set, poll_node drains
                per-node force-report targets and appends them as the 2nd positional
                element of the get-RPC args, bypassing firmware deadband for one cycle.
                See OnDemandReadQueue for details.
            node_stuck_monitor: Optional NodeStuckMonitor for burst-classifier
                behavior. Defaults to a fresh NodeStuckMonitor with default
                thresholds when not provided.
            broadcast_status_provider: Optional BroadcastStatusProvider supplying
                the 16-bit word every advertisement carries. When None, the
                gateway reads NullBroadcastStatusProvider and every advert
                carries 0x0000.
            meshes: The meshes the gateway polls and advertises on, one
                ``MeshSweep`` each. Default: ``DEFAULT_MESH_ROUTE``, one Wi-SUN
                mesh on the sub-GHz radio with no pinned route, a single-mesh
                gateway.
            mesh_of: Which mesh a node registering from an address is on, or
                ``None`` when no mesh's prefix holds it. Default: the only
                mesh, when there is one.
            accepts_source: Whether a registration from a source (the
                datagram's ``(address, port[, flowinfo, scope_id])``) came
                from one of the meshes; one that did not is refused and
                counted in ``registrations_refused``. Default: every source
                (an in-memory mesh, which nothing off the host reaches).
            links: Every device's links (``src/mesh/device_links.py``), the
                map from a mesh's link MAC to the device it belongs to.
                Default: an empty map that persists nowhere.
            strict_ids: Drop a registration whose ids are not EUI-64s. True
                where every mesh's border router says its ids are EUI-64s
                (``Capabilities.ids_are_eui64``); the mock fleet's ids are names.
        """
        self.rpc = rpc
        self.udp_rpc = udp_rpc
        self.multicast_address = multicast_address or f"[{ALL_NODES}]:{ADVERTISE_PORT}"
        self._sync_manager_factory = sync_manager_factory
        self._on_demand_read_queue = on_demand_read_queue
        # The tokenized log's reader (node_log_reader.py), set by the
        # composition root when the gateway keeps node logs. Its logSeq check
        # rides a node's poll, and its lget follows the poll in the same slot.
        self.log_reader: NodeLogReader | None = None
        # The feature sets learned from application bundles (the core's
        # learned-schema service), set by the composition root; None reads
        # every node with the compiled sets alone. Built sets are kept by blob.
        self.learned_sets: LearnedSetsSource | None = None
        self._learned_built: dict[bytes, FeatureSet] = {}

        # Domain NodeRegistry for per-node prior state used in sparse-delta
        # resolution. Plumbed in via set_node_registry() during lifespan
        # because NodeRegistry is constructed later than MeshService.
        self._node_registry: Any = None

        # The gateway's own settings (can be updated at runtime); each mesh's
        # polling knobs live on its sweep.
        self._config = self._default_config()
        tuning = {k: v for k, v in (mesh_config or {}).items() if k in MESH_TUNING_KEYS}
        if mesh_config:
            self._config.update({k: v for k, v in mesh_config.items() if k not in MESH_TUNING_KEYS})

        # One sweep per mesh, in the order given. A gateway's CoAP socket,
        # node registry and context reset are shared by every mesh; what is
        # polled when, and the health measured by it, is each mesh's own.
        routes = list(meshes) if meshes is not None else [DEFAULT_MESH_ROUTE]
        self.sweeps: dict[str, MeshSweep] = {route.id: MeshSweep(route, tuning) for route in routes}
        only = routes[0].id if len(routes) == 1 else None
        self._mesh_of: Callable[[str], str | None] = mesh_of or (lambda _address: only)

        # Burst-classifier NodeStuckMonitor (built after _config so the
        # threshold is available from _config).
        self._node_stuck_monitor: NodeStuckMonitor = node_stuck_monitor or NodeStuckMonitor(
            threshold_sec=self._config["node_stuck_threshold_sec"],
        )
        # FgetPayloadMonitor — injected post-construction by the
        # composition root via set_fget_payload_monitor(); poll_node reads it.
        self._fget_payload_monitor: Any = None

        # Keyed by device id (``src/mesh/device_links.py``); each twin's
        # ``link_mac`` names the link it is polled through.
        self.registered_nodes: dict[str, TransportNodeProxy] = {}
        self.nodes_by_uri: dict[str, TransportNodeProxy] = {}
        self.links = links if links is not None else DeviceLinks()
        self._strict_ids = strict_ids
        self._invalid_registration_records: ThrottledRecorder[str] = ThrottledRecorder(
            INGEST_FAILURE_RECORD_INTERVAL_SEC, ERROR_RECORD_THROTTLE_MAX_KEYS
        )
        self._accepts_source: Callable[[tuple[Any, ...]], bool] = accepts_source or (lambda _source: True)
        # Registrations refused because they came from off every mesh, and
        # which refused addresses were recorded within the interval.
        self.registrations_refused = 0
        self._refused_registration_records: ThrottledRecorder[str] = ThrottledRecorder(
            INGEST_FAILURE_RECORD_INTERVAL_SEC, ERROR_RECORD_THROTTLE_MAX_KEYS
        )

        # Where every poll is ingested (set_poll_ingest), and the observers
        # told of each poll after it. With no port, nothing ingests a poll,
        # so no report is ever acknowledged.
        self._poll_ingest: PollIngestPort | None = None
        self.update_callbacks: set[Any] = set[Any]()

        # Ordered observer list for ONLINE<->OFFLINE transitions. Uses list
        # (not set) so observers run in registration order — order is not
        # load-bearing for correctness, but determinism simplifies debugging.
        self._status_change_observers: list[NodeStatusChangeObserver] = []

        # Observers notified when an already-registered node re-registers
        # (the first registration since it last answered a poll). The devices context uses this to
        # mark the node's feature accumulator for reclassification on the
        # next poll — see Node.mark_for_reclassification. Brand-new node
        # registrations do NOT fire this — they have no state to reset.
        self._registration_observers: list[RegistrationObserver] = []

        # Polls a sweep stopped waiting for (see _await_sweep); each
        # removes itself when it finishes, and stop cancels the rest.
        self._sweep_stragglers: set[asyncio.Task[Any]] = set()

        # The word each advert carries comes from the provider a pack gives,
        # built from the word last broadcast before a restart so the bootstrap
        # advert replays it. With none, every advert carries 0x0000.
        self._broadcast_status: BroadcastStatusProvider = (
            broadcast_status_provider if broadcast_status_provider is not None else NullBroadcastStatusProvider()
        )

        # Context reset state. A reset fires only on evidence about the socket
        # (the recvq watchdog and the fast post-ICMP check), never on a count.
        self.context_reset_in_progress = False
        self.context_reset_count = 0
        self.last_context_reset: float = 0

        # Diagnostic: classified poll failure log and context reset history
        self._poll_failure_log: deque[Any] = deque[Any](maxlen=500)
        # Each reset writes two entries (started + completed, or started +
        # failed), so the entry cap is roughly half the reset cap. A ring too
        # small for a day of hourly resets would silently truncate the
        # rolling-24h count and the dashboard's reset timeline; 500 entries
        # covers ~250 resets/day with the same bounded-memory guarantee.
        self._context_reset_log: deque[Any] = deque[Any](maxlen=500)

        # When any node on any mesh last answered. The recvq checks read it,
        # because a dead socket reader deafens every mesh at once.
        self._last_any_node_success_monotonic: float = monotonic()
        self._context_reset_trigger: str = ""

        # CoAP receive-queue watchdog state. The detector holds the two-sample
        # stall rule; the fire anchor rate-limits recovery. Tests inject a
        # fake sampler by replacing _recvq_read_fn.
        self._recvq_detector = RecvqStallDetector()
        self._recvq_last_fire_monotonic: float = 0.0
        self._recvq_read_fn: Callable[[], int | None] = self._read_coap_recvq

        # Fast post-ICMP reader check: one probe in flight at a time, holding
        # the "last success" anchor captured when it was armed.
        self._recvq_fast_probe = RecvqGrowthProbe()
        self._recvq_fast_task: asyncio.Task[None] | None = None
        self._recvq_fast_armed_success_anchor: float = 0.0

        # Optional probe set by MeshService when a TxWedgeDetector is running;
        # read by reset forensics to annotate resets fired during an RF-side
        # fault (where a socket reset cannot help).
        self._tx_wedge_probe: Callable[[], bool] | None = None

        # Expedited poll: event + pending set for immediate polling after property changes
        # The set deduplicates (multiple writes to the same node = one poll);
        # the event provides instant wake-up for the dedicated expedited loop.
        self._expedited_event = asyncio.Event()
        self._expedited_pending: set[str] = set()

        # The rules for when a node is expected to go silent (a reboot, a
        # firmware install), handed what each poll delivers and reports and
        # asked about each failure. With none, every failure counts.
        self._expected_down: ExpectedDownPort | None = None

        # ErrorStore records per (mac, "feature.prop") for a value the codec
        # could not coerce — see _record_coercion_failures for why these are
        # throttled where schema_mismatch is not.
        self._coercion_failure_records: ThrottledRecorder[tuple[str, str]] = ThrottledRecorder(
            COERCION_FAILURE_RECORD_INTERVAL_SEC, ERROR_RECORD_THROTTLE_MAX_KEYS
        )

        # ErrorStore records per mac for a poll that was answered but could
        # not be ingested — throttled for the same reason.
        self._ingest_failure_records: ThrottledRecorder[str] = ThrottledRecorder(
            INGEST_FAILURE_RECORD_INTERVAL_SEC, ERROR_RECORD_THROTTLE_MAX_KEYS
        )

        # Broadcast-word wake-up: event set by broadcast_word_changed() when the
        # status word actually changes; the periodic advertise loop wakes on this
        # (or on the regular 10s timeout) and re-emits. This eliminates the 0-10s
        # latency between a word change and the nodes hearing it.
        # Mirrors the _expedited_event pattern above.
        self._broadcast_flag_changed = asyncio.Event()

        # Advertise gate: blocks recurring advertisements until the pack that
        # holds it (PackServices.advertise_gate) signals ready, or the core
        # opens it when none does. The first advertisement is sent immediately
        # so nodes can register (a pack may need their reports to decide the
        # word); subsequent advertisements wait on this event so that recurring
        # broadcasts carry the decided status_word, not the seed.
        self._advertise_ready: asyncio.Event = asyncio.Event()

        # Advertisement hash (stable across iterations, regenerated per gateway instance)
        self._adv_hash = secrets.token_bytes(8)

        # Performance logging (opt-in)
        self.traffic_logger = traffic_logger
        self.performance_monitor = performance_monitor
        self.time_jump_detector = time_jump_detector

        # Register handlers: nodes register over UDP
        self.udp_rpc.register_handler("register", self.handle_registration)

    def set_node_registry(self, registry: Any) -> None:
        """Late-bind the NodeRegistry used for sparse-delta prior-state lookup.

        Called from app.py's lifespan after the device aggregate registries are
        constructed, since MeshService starts before NodeRegistry
        exists. With no registry attached, poll_node passes prior_state=None
        to decode_inbound_partial — sparse deltas resolve against init_value
        baselines, which is correct for the first poll of every node anyway.
        """
        self._node_registry = registry

    def _prior_feature_data(self, mac: str) -> dict[str, dict[str, Any]] | None:
        """Snapshot the node's prior feature_data for codec sparse-delta resolution.

        Returns None if no NodeRegistry is attached (start-of-process or
        deliberately unwired in tests). The codec interprets None as "no
        prior" and resolves sparse deltas against init_value baselines.
        """
        if self._node_registry is None:
            return None
        return self._node_registry.get_feature_data_snapshot(mac)

    def node_learned_sets(self, mac: str) -> dict[str, FeatureSet]:
        """The sets learned from the bundle a node runs, by name, that no compiled set shadows."""
        if self.learned_sets is None:
            return {}
        schema = node_schema({}, self._prior_feature_data(mac), self.learned_sets, self._learned_built)
        return {fs.name: fs for fs in schema.learned.values()}

    def node_learned_hints(self, mac: str) -> dict[str, Mapping[str, Any]]:
        """The spec hints of each of ``node_learned_sets``, by set name."""
        if self.learned_sets is None:
            return {}
        names = self.node_learned_sets(mac)
        sets = self.learned_sets.sets_for(node_app_state({}, self._prior_feature_data(mac)))
        return {s.name: s.hints for s in sets.values() if s.name in names}

    @property
    def config(self) -> dict[str, Any]:
        """The gateway's own settings (a copy); each mesh's polling knobs are ``sweeps[id].tuning``."""
        return self._config.copy()

    def update_config(self, new_config: dict[str, Any], mesh_id: str | None = None) -> None:
        """Update settings at runtime; changes take effect on the next loop iteration.

        The ``MESH_TUNING_KEYS`` go to the mesh ``mesh_id`` names, or to every
        mesh when it is ``None``; the rest are the gateway's.

        Raises:
            KeyError: For a ``mesh_id`` the gateway does not run.
        """
        for sweep in [self.sweeps[mesh_id]] if mesh_id is not None else self.sweeps.values():
            sweep.update_tuning(new_config)
        own = {k: v for k, v in new_config.items() if k not in MESH_TUNING_KEYS}
        if not own:
            return
        self._config.update(own)
        log.info(f"Gateway mesh config updated: {own}")
        if "node_stuck_threshold_sec" in own:
            self._node_stuck_monitor.set_threshold(self._config["node_stuck_threshold_sec"])
            log.info("NodeStuckMonitor threshold set to %.0fs", self._config["node_stuck_threshold_sec"])

    async def _send_poll_rpc(
        self, node_twin: Any, rpc_verb: str, rpc_args: Any, rpc_timeout: float, *, probe: bool, timing: MeshTiming
    ) -> Any:
        """Send one poll, asking again while the node answers busy (5.03).

        A busy node is holding its data model for its application (the node core's
        ``dm.batch()``). It refuses at once rather than stall its event loop,
        and is free again within a moment, so asking again inside a short
        window turns the refusal into a late answer instead of a lost cycle.
        The desired values ride every attempt: a busy node applied none of
        them. Any other answer, and a refusal outlasting the window, goes to
        the caller.
        """
        # Imported here, not at module scope: the exception type lives in
        # core, and the mesh slice keeps core off its module imports.
        from src.core.devices.exceptions import MeshNodeRpcError

        deadline = monotonic() + BUSY_RETRY_WINDOW_SEC
        while True:
            try:
                return await self.rpc.send_rpc_with_timeout(
                    node_twin.uri, rpc_verb, rpc_args, timeout=rpc_timeout, probe=probe, timing=timing
                )
            except MeshNodeRpcError as e:
                if e.code != COAP_SERVICE_UNAVAILABLE or monotonic() + BUSY_RETRY_INTERVAL_SEC > deadline:
                    raise
                log.info("Node %s is busy (%s); asking again", node_twin.mac, e.code_name)
                await sleep(BUSY_RETRY_INTERVAL_SEC)

    def _record_refused_poll(
        self, node_twin: Any, exc: MeshNodeRpcError, rpc_verb: str, pending_data: dict[str, Any], *, full: bool
    ) -> None:
        """Account for a poll the node answered with an error code.

        Any reply is contact: the node heard the poll and answered, so the
        connectivity counters record a response and the node stays, or comes
        back, ONLINE. Counting a refusal as silence once marked a node OFFLINE
        and raised its Offline alarm while it was answering every poll. What
        the node refused is a fault of its own, kept with the ingest
        accounting: an answered poll that produced no state.

        The desired values that rode the poll stay pending and ride the next
        one, tagged with the refusal, because firmware can decline a write it
        is momentarily not ready for.
        """
        if node_twin.record_successful_response():
            self._notify_status_change(node_twin.mac, ConnectionStatus.OFFLINE, ConnectionStatus.ONLINE)
        self._node_stuck_monitor.on_successful_poll(node_twin.mac)
        if pending_data and node_twin._sync_manager is not None:
            try:
                node_twin._sync_manager.mark_properties_refused(pending_data, exc.code, exc.code_name)
            except Exception:  # noqa: BLE001 -- diagnosis must never fail a poll
                log.warning("could not tag refused properties for %s", node_twin.mac, exc_info=True)
        self._record_ingest_failure(node_twin, exc, rpc_verb, error_code="poll_refused", full=full)

    def _record_ingest_failure(
        self,
        node_twin: Any,
        exc: Exception,
        rpc_verb: str,
        *,
        full: bool,
        error_code: str = "poll_ingest_error",
        forced: tuple[dict[str, list[str]], float] | None = None,
    ) -> None:
        """Account for a poll the node answered that produced no state: this
        gateway could not ingest the reply, or the node refused the poll
        (``_record_refused_poll``).

        Deliberately does NOT touch the connectivity counters. `failed_polls`
        answers "is this node reachable?", and the node just proved it is —
        driving it OFFLINE here would report a radio problem that does not
        exist and stop the polling that might recover. The honest signal is a
        node that is online and not ingesting, which is what these fields say.

        One-shot writes still get their verdict, exactly as on the transport
        failure paths: the write rode a poll whose response was thrown away, so
        the gateway cannot claim it was applied, and the operator's recovery is
        to press the control again.
        """
        node_twin.consecutive_ingest_failures = getattr(node_twin, "consecutive_ingest_failures", 0) + 1
        node_twin.last_ingest_failure_at = epoch()
        reason = f"{type(exc).__name__}: {exc}"[:200]
        node_twin.last_ingest_failure_reason = reason
        log.error(
            "❌ Node %s answered but the poll produced no state (%s, consecutive=%d)",
            node_twin.mac,
            reason,
            node_twin.consecutive_ingest_failures,
        )

        mac = str(node_twin.mac)
        if self._ingest_failure_records.admit(mac):
            error_store = get_error_store()
            if error_store is not None:
                error_store.record_exception(
                    exc,
                    component="mesh.poll",
                    error_code=error_code,
                    severity=Severity.MEDIUM,
                    context={
                        "node": mac,
                        "verb": rpc_verb,
                        "exc_type": type(exc).__name__,
                        "consecutive_ingest_failures": node_twin.consecutive_ingest_failures,
                    },
                )

        try:
            node_twin._sync_manager.fail_one_shots_after_missed_poll()
        except Exception:  # noqa: BLE001 -- accounting must never fail a poll
            log.warning("could not fail one-shots for %s after an ingest failure", mac, exc_info=True)

        # Make the miss visible downstream the same way the transport failure
        # paths do — the view-model cache drops it if nothing actually changed.
        # Guarded: this is the handler for something that already went wrong, so
        # it must not be able to raise a second exception out of the poll.
        try:
            self._ingest(node_twin, full=full, forced=forced)
        except Exception:  # noqa: BLE001 -- accounting must never fail a poll
            log.warning("observer notify failed for %s after an ingest failure", mac, exc_info=True)

    def _record_coercion_failures(self, mac: str, failures: dict[str, str]) -> None:
        """Surface properties the codec dropped from a poll, without flooding.

        `failures` is `decode_inbound_partial`'s coercion channel:
        {"feature.prop": "ExcType: message"}. Each entry becomes an ErrorStore
        record with error_code "decode_error" (distinct from
        "schema_mismatch", which is version skew — different remediation).

        Throttled to one record per (node, property) per
        COERCION_FAILURE_RECORD_INTERVAL_SEC. A coercion failure is
        deterministic on the same bytes, so a device with one bad property
        fails it on every poll; recording every occurrence would fill the
        500-entry ring in a few hours and evict every other component's
        records. The unknown-key path is deliberately left per-poll — its
        cadence is part of that contract and covered by its own tests.
        """
        error_store = get_error_store()
        if error_store is None:
            return
        now_epoch = epoch()
        for path, msg in failures.items():
            if not self._coercion_failure_records.admit((str(mac), path)):
                continue
            feature, _, prop = path.partition(".")
            error_store.record(
                ErrorRecord(
                    timestamp=now_epoch,
                    error_code="decode_error",
                    severity=Severity.MEDIUM,
                    component="mesh.codec",
                    message=f"Node {mac}: dropped {path} ({msg})",
                    context={"node": str(mac), "feature": feature, "prop": prop},
                )
            )

    def set_fget_payload_monitor(self, monitor: Any) -> None:
        """Inject the FgetPayloadMonitor after construction.

        The composition root builds the monitor once observability is up and
        wires it in here so ``poll_node`` can report fget payloads. Typed port
        replacing a direct ``gateway._fget_payload_monitor = ...`` reach-through.
        """
        self._fget_payload_monitor = monitor

    def set_expected_down(self, port: ExpectedDownPort) -> None:
        """Set the rules for when a node is expected to go silent (``ExpectedDownPort``)."""
        self._expected_down = port

    def _failure_is_expected(self, node_twin: TransportNodeProxy, reason: str) -> bool:
        """Whether a poll failure is part of a reboot the node is expected to make: if so, nothing counts it."""
        return self._expected_down is not None and self._expected_down.failure_is_expected(node_twin.mac, reason)

    @property
    def broadcast_status(self) -> BroadcastStatusProvider:
        """The provider every advertisement reads its status word from."""
        return self._broadcast_status

    @property
    def mcast_status_word(self) -> int:
        """Live 16-bit broadcast word: the value the next advert carries.

        Read through to the provider, the single source of truth for the
        advertised word.
        """
        return self._broadcast_status.current_status_word()

    def current_status_word(self) -> int:
        """Read back the live 16-bit broadcast word (the value the next advert carries).

        A command that changes the broadcast word reads it back here to persist
        the value nodes actually receive.
        """
        return self.mcast_status_word

    def broadcast_word_changed(self) -> None:
        """Send the next advertisement now: the word it carries has changed.

        Whoever changes the provider's word calls this, so a change reaches the
        nodes at once rather than at the next advertisement interval. Calls
        before the advertise loop consumes the wake coalesce into one advert,
        which carries the latest word.
        """
        self._broadcast_flag_changed.set()

    def cache_node_by_uri(self, node_uri: str, node_twin: TransportNodeProxy) -> None:
        """Cache a node by its URI for quick lookup."""
        self.nodes_by_uri[node_uri] = node_twin

        stale_uris = [uri for uri, twin in self.nodes_by_uri.items() if twin.mac == node_twin.mac and uri != node_uri]
        for uri in stale_uris:
            del self.nodes_by_uri[uri]

    def set_poll_ingest(self, port: PollIngestPort) -> None:
        """Set where every poll is ingested; a node's report is acknowledged only once it lands there."""
        self._poll_ingest = port

    def _ingest(
        self,
        node_twin: TransportNodeProxy,
        update_data: dict[str, Any] | None = None,
        *,
        full: bool,
        forced: tuple[dict[str, list[str]], float] | None = None,
    ) -> bool:
        """Hand one poll to the ingest port, then tell the update observers.

        ``forced`` is the on-demand batch the poll drained (its name-keyed
        targets and their latency in milliseconds). Returns whether the poll
        landed: an ingest port is set and its ``ingest`` returned. A port
        that raises is logged here, never re-raised, so a poll's own
        accounting is never cut short by the ingest behind it.
        """
        landed = False
        if self._poll_ingest is not None:
            try:
                self._poll_ingest.ingest(
                    node_twin,
                    update_data or {},
                    full=full,
                    forced_targets=forced[0] if forced else None,
                    forced_latency_ms=forced[1] if forced else None,
                )
                landed = True
            except Exception:
                log.exception("❌ Ingest failed for %s", node_twin.mac)
        self._notify_update_observers(node_twin, update_data)
        return landed

    def register_update_callback(self, callback: Callable[[TransportNodeProxy, dict[str, Any]], None]) -> None:
        """Register a callback to be notified when a node's digital twin is updated.
        This is a primary way for users to be notified of new nodes and data updates.
        The second parameter is the change dataset received from the node on the last poll.
        If it's an empty dict, it means the node was polled but had no new data.

        Args:
            callback: A callable that takes a TransportNodeProxy and update data as arguments and returns None
        """
        self.update_callbacks.add(callback)

    def unregister_update_callback(self, callback: Callable[[TransportNodeProxy, dict[str, Any]], None]) -> None:
        """Unregister a previously registered update callback.

        Args:
            callback: The callback to remove
        """
        self.update_callbacks.discard(callback)
        log.info(
            f"📋 Unregistered update callback: {callback.__name__ if hasattr(callback, '__name__') else str(callback)}"
        )

    def register_registration_observer(self, observer: RegistrationObserver) -> None:
        """Register a callable notified on re-registration of a known MAC.

        Fired from ``handle_registration`` for the first registration since
        the node last answered a poll — a previously-offline node
        reconnecting, or an online one announcing itself again. NOT fired
        on brand-new node registrations or on repeats with no answer in
        between.

        Observers must be synchronous and tolerate being called for any
        MAC; they receive the MAC string as the sole argument. Exceptions
        in one observer do NOT prevent subsequent observers from running.
        """
        if observer not in self._registration_observers:
            self._registration_observers.append(observer)

    def _notify_registration(self, mac: str) -> None:
        """Fire registration observers. Called internally from re-registration paths.

        Isolates observer exceptions so a misbehaving observer cannot
        prevent the rest from receiving the notification or crash the
        gateway. Mirrors the shape of ``_notify_status_change``.
        """
        for observer in self._registration_observers:
            try:
                observer(mac)
            except Exception:
                log.exception("Registration observer raised for %s", mac)

    def register_status_change_observer(self, observer: NodeStatusChangeObserver) -> None:
        """Register a callable notified on ONLINE<->OFFLINE transitions.

        Observers are called synchronously in registration order inside the
        asyncio event loop. Exceptions in one observer do NOT prevent
        subsequent observers from running. Duplicate registrations (same
        callable identity) are silently ignored.

        Observers must be synchronous. If they need to do async work, they
        must schedule it via asyncio.create_task from inside the callback.
        """
        if observer not in self._status_change_observers:
            self._status_change_observers.append(observer)

    def _notify_status_change(
        self,
        mac: str,
        old: ConnectionStatus,
        new: ConnectionStatus,
    ) -> None:
        """Fire observers for a single status transition. Called internally.

        Guards against the no-op case (old == new) and isolates observer
        exceptions so that one misbehaving observer does not prevent the
        rest from receiving the notification or crash the gateway.
        """
        if old == new:
            return  # idempotent guard — defence-in-depth
        for observer in self._status_change_observers:
            try:
                observer(mac, old, new)
            except Exception:
                log.exception(
                    "Status-change observer raised for %s (%s -> %s)",
                    mac,
                    old.value,
                    new.value,
                )

    def _notify_update_observers(
        self, node_twin: TransportNodeProxy, update_data: dict[str, Any] | None = None
    ) -> None:
        """Notify all registered observers that a node twin has been updated."""
        if self.update_callbacks:
            log.debug(f"🔔 Notifying {len(self.update_callbacks)} observers of update for {node_twin.mac}")
            # If no update data provided, pass empty dict
            if update_data is None:
                update_data = {}
            for callback in self.update_callbacks:
                try:
                    callback(node_twin, update_data)
                except Exception:
                    log.exception(f"❌ Error in update callback {callback}")

    async def handle_registration(self, remote_addr: tuple[Any, ...], args: list[Any]) -> None:
        """Handles registration with deduplication, reconnection detection and moves between links.

        ``args`` is ``[link_mac, device_id]``, or ``[mac]`` from older
        firmware. The registry is keyed by device id; a registration from a
        link the device is not active on moves it there
        (``src/mesh/device_links.py``).
        """
        if not self._accepts_source(remote_addr):
            self._refuse_registration(remote_addr[0], args)
            return
        ids = registration_ids(args, strict=self._strict_ids)
        if ids is None:
            self._record_invalid_registration(remote_addr[0], args)
            return
        link_mac, node_mac = ids

        # A registration datagram means the node (re)booted, so what the
        # expected-down rules held from before the reboot is stale. Told
        # unconditionally (before dedup gating) so duplicates can't strand it.
        if self._expected_down is not None:
            self._expected_down.forget(node_mac)

        # Poll every node at the single well-known CoAP port (5683) at the
        # address it registered from — the port is never derived from the node
        # name. Real nodes are each their own IPv6 address on 5683 and the
        # mock fleet mirrors that, so address routing is
        # uniform for every fleet and a runtime fleet swap can't alias a new
        # node onto a departed node's reused port.
        node_uri = f"coap://[{remote_addr[0]}]:{COAP_PORT}"
        mesh_id = self._registering_mesh(node_mac, remote_addr[0])
        if mesh_id is None:
            return

        self._drop_seeded_placeholder(link_mac, node_mac)

        if node_mac in self.registered_nodes:
            existing_twin = self.registered_nodes[node_mac]
            self._count_registration(existing_twin)
            moving = (existing_twin.mesh_id, existing_twin.link_mac) != (mesh_id, link_mac)
            if moving and not self._may_move(existing_twin, mesh_id, link_mac):
                return

            # A registration proves the node can hear the gateway, not that
            # the gateway can reach it, so it leaves the status alone: the
            # node's first poll reply brings it online through
            # record_successful_response, the one path every recovery takes,
            # so the alarm clear, the sync re-queue and roll-out recovery fire
            # once, on a real answer. It does put a node that is not online
            # first on the next sweep, since a node announcing itself is the
            # likeliest to answer. Every registration does this, repeats
            # included: the first one's probe can be lost, and a node that
            # keeps announcing itself should keep being asked.
            if existing_twin.status != ConnectionStatus.ONLINE:
                existing_twin.mark_retry_due()

            # Firmware sends `register` only while it holds no proof the
            # gateway has reached it, and re-sends it on every advertisement
            # until a request arrives. Repeats with no answer in between are
            # therefore one episode; an answer since the last registration
            # means this one is news (a reboot, or contact lost and regained).
            if (
                existing_twin.uri == node_uri
                and existing_twin.registration_response_count == existing_twin.response_count
            ):
                self._note_repeat_registration(existing_twin)
                return
            existing_twin.registration_response_count = existing_twin.response_count

            if existing_twin.status == ConnectionStatus.OFFLINE:
                log.info(f"🔄 Node {node_mac} registered while offline; polling it first next sweep")
            else:
                log.info(f"📝 Node re-registered: {node_mac} at {node_uri}")

            existing_twin.update_uri(node_uri)
            if moving:
                log.info(
                    f"🔀 Node {node_mac} moved from {existing_twin.link_mac} on the {existing_twin.mesh_id} mesh "
                    f"to {link_mac} on the {mesh_id} mesh"
                )
                self.links.activate(
                    node_mac,
                    mesh_id,
                    link_mac,
                    remote_addr[0],
                    heard_at=epoch(),
                    left_heard_at=existing_twin.last_response_time,
                    now_monotonic=monotonic(),
                )
                existing_twin.mesh_id = mesh_id
                existing_twin.link_mac = link_mac
            else:
                self.links.activate(node_mac, mesh_id, link_mac, remote_addr[0], heard_at=epoch())
            existing_twin.needs_full_read = True  # force full baseline on next poll
            self.cache_node_by_uri(node_uri, existing_twin)

            # Tell the devices context that the node just announced itself
            # again — its next poll's feature set is authoritative and should
            # replace the accumulated set rather than union with it. See
            # Node.mark_for_reclassification for the receiver.
            self._notify_registration(node_mac)
        else:
            log.info(f"✅ New node registered: {node_mac} at {node_uri}")
            # OFFLINE, as a seeded node is: nothing has answered yet, and the
            # sweep polls only ONLINE and OFFLINE nodes.
            known = self.links.active(node_mac)
            if known is not None and (known.mesh_id, known.link_mac) != (mesh_id, link_mac):
                # Known from before a restart on another link: still a move.
                log.info(f"🔀 Node {node_mac} moved from {known.link_mac} on the {known.mesh_id} mesh to {link_mac}")
            self.links.activate(node_mac, mesh_id, link_mac, remote_addr[0], heard_at=epoch())
            twin = self._add_node(node_mac, node_uri, mesh_id, link_mac=link_mac)
            self._count_registration(twin)
            twin.registration_response_count = twin.response_count
            twin.status = ConnectionStatus.OFFLINE
            twin.mark_retry_due()

    @staticmethod
    def _count_registration(twin: TransportNodeProxy) -> None:
        twin.registrations_received += 1
        twin.last_registration_at = epoch()

    @staticmethod
    def _note_repeat_registration(twin: TransportNodeProxy) -> None:
        """Count a repeat registration, and say so at INFO once per ``REPEAT_REGISTRATION_LOG_INTERVAL_SEC``.

        A repeat changes nothing but the retry above, so it once went to DEBUG,
        and a field log could not show that a node was being heard at all
        while it went unpolled. One line a minute per node says it, with the
        count, without a line per advertisement.
        """
        twin.registrations_repeated += 1
        twin.repeats_since_logged += 1
        now = monotonic()
        if (
            twin.repeat_logged_monotonic is not None
            and now - twin.repeat_logged_monotonic < REPEAT_REGISTRATION_LOG_INTERVAL_SEC
        ):
            log.debug(f"Repeat registration from {twin.mac} (no answer since the last one)")
            return
        log.info(
            f"📝 {twin.mac} is still registering with no answer from it in between "
            f"({twin.status.value}): {twin.repeats_since_logged} repeats since the last of these lines, "
            f"{twin.registrations_repeated} in all"
        )
        twin.repeat_logged_monotonic = now
        twin.repeats_since_logged = 0

    def _record_invalid_registration(self, address: str, args: list[Any]) -> None:
        """Log and record a dropped registration, once per address per ``INGEST_FAILURE_RECORD_INTERVAL_SEC``.

        A node re-sends ``register`` on every advertisement until it is polled,
        so one bad firmware build would otherwise record every ten seconds.
        """
        if not self._invalid_registration_records.admit(address):
            return
        log.warning(f"Dropping registration from {address} with invalid ids {args!r}")
        error_store = get_error_store()
        if error_store is not None:
            error_store.record(
                ErrorRecord(
                    timestamp=epoch(),
                    error_code="mesh.registration_invalid",
                    severity=Severity.MEDIUM,
                    component="mesh.gateway",
                    message=f"Registration from {address} dropped: ids are not EUI-64s",
                    context={"address": address, "args": repr(args)[:200]},
                )
            )

    def _refuse_registration(self, address: str, args: list[Any]) -> None:
        """Count a registration from off every mesh, and log and record it once per address per interval.

        Nothing of it is acted on: no record is made or moved, no marker
        cleared. The ids it carries are only logged, as it claimed them.
        """
        self.registrations_refused += 1
        if not self._refused_registration_records.admit(address):
            return
        log.warning(f"Refusing registration from {address}, which is on no mesh (it claimed {args!r:.80})")
        error_store = get_error_store()
        if error_store is not None:
            error_store.record(
                ErrorRecord(
                    timestamp=epoch(),
                    error_code="mesh.registration_off_mesh",
                    severity=Severity.HIGH,
                    component="mesh.gateway",
                    message=f"Registration from {address} refused: the address is on no mesh",
                    context={"address": address, "args": repr(args)[:200]},
                )
            )

    def _may_move(self, twin: TransportNodeProxy, mesh_id: str, link_mac: str) -> bool:
        """Whether a registration may move ``twin``'s device to (mesh, link) now; logs a refusal or a flap."""
        now = monotonic()
        refused = self.links.refuse_move(twin.mac, now)
        if refused is not None:
            log.warning(
                f"⏸️  Not moving {twin.mac} from {twin.link_mac} on {twin.mesh_id} to {link_mac} on {mesh_id}: "
                f"{refused}. Two units claiming one id, or firmware on both meshes?"
            )
            return False
        if self.links.is_flap(twin.mac, mesh_id, link_mac, now):
            log.warning(
                f"🔁 {twin.mac} is back on {link_mac} on {mesh_id}, which it left under two minutes ago: "
                "firmware on both meshes, or two units claiming one id?"
            )
            error_store = get_error_store()
            if error_store is not None:
                error_store.record(
                    ErrorRecord(
                        timestamp=epoch(),
                        error_code="mesh.device_link_flap",
                        severity=Severity.MEDIUM,
                        component="mesh.gateway",
                        message=f"{twin.mac} moved back to {link_mac} on {mesh_id}",
                        context={"device_id": twin.mac, "mesh_id": mesh_id, "link_mac": link_mac},
                    )
                )
        return True

    def _drop_seeded_placeholder(self, link_mac: str, device_id: str) -> None:
        """Forget a twin the seed keyed by ``link_mac`` once that link registers as another device.

        The routing-graph seed knows only link MACs, so a link it has not seen
        registered is added under its MAC. When the link registers under a
        different device id, that twin was a guess about the same radio.
        """
        if link_mac == device_id:
            return
        placeholder = self.registered_nodes.get(link_mac)
        if placeholder is not None and placeholder.link_mac == link_mac and placeholder.mac == link_mac:
            log.info(f"🔗 Seeded {link_mac} is a link of {device_id}; dropping the seeded twin")
            self._forget_twin(link_mac)

    def _registering_mesh(self, node_mac: str, address: str) -> str | None:
        """The mesh a node registering from ``address`` is on, or ``None`` to ignore it.

        A gateway with one mesh puts every node on it. With two, the mesh is
        the one whose interface carries the address's prefix; an address in
        neither (which a node on either mesh cannot have) goes to the first
        mesh with a warning, so the node is still polled.
        """
        if not self.sweeps:
            log.warning(f"Ignoring registration from {node_mac} at {address}: no mesh is running")
            return None
        mesh_id = self._mesh_of(address)
        if mesh_id is None or mesh_id not in self.sweeps:
            mesh_id = next(iter(self.sweeps))
            log.warning(f"No mesh's prefix holds {address} ({node_mac}); counting it on the {mesh_id} mesh")
        return mesh_id

    def seed_routed_nodes(self, routed: Iterable[RoutedNode], mesh_id: str = DEFAULT_MESH_ID) -> int:
        """Add every routed node the registry lacks, as OFFLINE. Returns how many.

        Registration needs a multicast advertisement to reach the node and an
        unacknowledged datagram to come back, so the deeper the node the longer
        the gateway can go without knowing it exists — and a node that routes
        for others while never registering is never polled at all. The border
        router's routing graph knows every node it routes to.

        A seeded node is OFFLINE because nothing has answered yet: the offline
        retry polls it on its own interval and the first reply brings it online
        through the normal recovery path, so a node that is listed but not
        reachable costs one attempt per retry interval and nothing else.
        Registration stays the authority for a node's address — it overwrites
        whatever the seed guessed — so only unknown MACs are added here, on
        ``mesh_id``, the mesh whose border router routes to them.

        A routed node's MAC is a link MAC: it resolves through the link map to
        its device, and seeding never moves a device. A device the gateway
        already polls is left alone, whichever link the graph lists, and so is
        one whose active link on record is another (a graph keeps a departed
        node until its route lifetime ends, hours on Wi-SUN); that device will
        register from where it is.
        """
        seeded = 0
        for node in routed:
            device_id = self.links.device_of(mesh_id, node.mac) or node.mac
            if device_id in self.registered_nodes:
                continue
            known = self.links.active(device_id)
            if known is not None and (known.mesh_id, known.link_mac) != (mesh_id, node.mac):
                continue
            node_uri = f"coap://[{node.ipv6}]:{COAP_PORT}"
            self._add_node(device_id, node_uri, mesh_id, link_mac=node.mac).status = ConnectionStatus.OFFLINE
            log.info(f"🌱 Seeded routed node {node.mac} at {node_uri} (unregistered; retried as offline)")
            seeded += 1
        return seeded

    def _add_node(
        self, node_mac: str, node_uri: str, mesh_id: str, *, link_mac: str | None = None
    ) -> TransportNodeProxy:
        """Create, index and return the transport twin for a device not yet known, on ``link_mac`` (default: its id)."""
        if self._sync_manager_factory is None:
            raise RuntimeError(
                "MeshGateway._sync_manager_factory must be wired before nodes are added; "
                "app.py's lifespan sets this to commands_manager.create_mesh_sync_manager."
            )
        sync_manager = self._sync_manager_factory(node_mac, None)
        twin = TransportNodeProxy(node_mac, node_uri, sync_manager=sync_manager, mesh_id=mesh_id, link_mac=link_mac)
        twin.needs_full_read = True  # commission only from a full read
        self.registered_nodes[node_mac] = twin
        self.cache_node_by_uri(node_uri, twin)
        return twin

    def release_node(self, mac: str) -> None:
        """The device record for *mac* is gone: keep polling it only if it is answering.

        An answering node is still on the mesh, so it is armed for a full read
        and re-commissions from its next poll. A node that is not answering is
        forgotten, its links with it — otherwise the offline retry probes a
        board that was pulled from the field for the rest of the process's life,
        and its links stay on record for good. If it does come back, its
        registration or the routing-graph seed adds it again as a new node.
        """
        twin = self.registered_nodes.get(mac)
        if twin is not None and twin.status is ConnectionStatus.ONLINE:
            twin.needs_full_read = True
            return
        if twin is not None:
            self._forget_twin(mac)
            log.info(f"🗑️  Forgot deleted node {mac} (not answering; no longer polled)")
        self.links.drop(mac)

    def _forget_twin(self, mac: str) -> None:
        """Stop polling a device: drop its twin and the per-node state the gateway holds for it."""
        del self.registered_nodes[mac]
        for uri in [uri for uri, cached in self.nodes_by_uri.items() if cached.mac == mac]:
            del self.nodes_by_uri[uri]
        self._expedited_pending.discard(mac)
        if self._expected_down is not None:
            self._expected_down.forget(mac)
        self._ingest_failure_records.forget(mac)
        self.links.forget(mac)

    async def advertise_once(self, sweeps: Iterable[MeshSweep] | None = None) -> None:
        """Send one multicast advertisement on each of ``sweeps``' meshes (default: every mesh).

        Constructs a timestamp (with optional time-jump detection) and
        broadcasts the advertisement via UDP multicast. Nodes that receive
        the advertisement will respond with registration RPCs, handled
        asynchronously by the 'register' handler.
        """
        # Get timestamp with optional time jump detection
        if self.time_jump_detector:
            timestamp, jump_event = self.time_jump_detector.get_timestamp_with_check()
            if jump_event:
                direction = "forward" if jump_event.jump_ms > 0 else "backward"
                log.warning(
                    f"⏰ TIME JUMP DETECTED: Wall clock jumped {direction} by "
                    f"{abs(jump_event.jump_ms):.1f}ms (monotonic elapsed: "
                    f"{jump_event.monotonic_elapsed_ms:.1f}ms, wall elapsed: "
                    f"{jump_event.wall_elapsed_ms:.1f}ms)"
                )
                # Record to ErrorStore so operators see this in /errors
                # alongside other transport-layer events. Mirrors the
                # mesh.codec schema_mismatch pattern in poll_node.
                error_store = get_error_store()
                if error_store is not None:
                    error_store.record(
                        ErrorRecord(
                            timestamp=epoch(),
                            error_code="time_jump_detected",
                            severity=Severity.HIGH,
                            component="mesh.gateway",
                            message=(f"Wall clock jumped {direction} by " f"{abs(jump_event.jump_ms):.1f}ms"),
                            context={
                                "jump_ms": jump_event.jump_ms,
                                "monotonic_elapsed_ms": jump_event.monotonic_elapsed_ms,
                                "wall_elapsed_ms": jump_event.wall_elapsed_ms,
                            },
                        )
                    )
        else:
            timestamp = int(1000 * epoch())  # Epoch time in ms

        # One advertisement per mesh, each by its own interface and from its
        # own source: nodes register back to the source they saw. A failure on
        # one mesh does not keep the advertisement off the other. Each carries
        # its own mesh's registration spread.
        status_word = self._broadcast_status.current_status_word()
        for sweep in self.sweeps.values() if sweeps is None else sweeps:
            spread = self.registration_spread(sweep.id)
            args = [self._adv_hash, timestamp, status_word, ADVERTISEMENT_RESPONSE_WINDOW_SEC, spread]
            log.debug(
                f"📢 Broadcasting UDP advertisement on the {sweep.id} mesh with hash {self._adv_hash[:8]!r}..., "
                f"registration spread {spread}s"
            )
            try:
                await self.udp_rpc.send_rpc(self.multicast_address, "advertisement", args, **sweep.route.send_kwargs())
            except Exception as exc:  # noqa: BLE001 -- one mesh's failure must not keep the advertisement off the others
                self._advertisement_failed(sweep, exc)
            else:
                sweep.last_advertisement_at = monotonic()
                self._advertisement_sent(sweep)

    def registration_spread(self, mesh_id: str) -> int:
        """The registration spread for mesh ``mesh_id`` now: its nodes that are not online are the ones to register."""
        not_online = sum(1 for n in self.nodes_on(mesh_id) if n.status != ConnectionStatus.ONLINE)
        return registration_spread_sec(not_online)

    @staticmethod
    def _advertisement_failed(sweep: MeshSweep, exc: Exception) -> None:
        """Log the first failure of a run; the rest go to DEBUG until one is sent.

        A mesh whose radio service is stopped has no interface to send by, and
        its advertisement fails every interval until the service is back. An
        ``OSError`` is that, and needs no traceback; anything else is a fault
        here, and gets one, once.
        """
        sweep.advertisement_failures += 1
        if sweep.advertisement_failing_since is not None:
            log.debug(f"The advertisement on the {sweep.id} mesh failed again: {exc}")
            return
        sweep.advertisement_failing_since = monotonic()
        message = f"📢 Cannot send the advertisement on the {sweep.id} mesh: {exc}; retrying every interval"
        if isinstance(exc, OSError):
            log.warning(message)
        else:
            log.error(message, exc_info=exc)

    @staticmethod
    def _advertisement_sent(sweep: MeshSweep) -> None:
        if sweep.advertisement_failing_since is None:
            return
        log.info(
            f"📢 The advertisement on the {sweep.id} mesh is sent again, after "
            f"{duration_since_monotonic(sweep.advertisement_failing_since):.0f}s and "
            f"{sweep.advertisement_failures} failed"
        )
        sweep.advertisement_failing_since = None
        sweep.advertisement_failures = 0

    def signal_advertise_ready(self) -> None:
        """Unblock recurring advertisements: the word they carry is decided.

        The first advertisement is sent immediately at startup to trigger
        node registration. Subsequent advertisements are blocked on this
        event until the gate's holder (or, with none, the core) calls this.
        """
        self._advertise_ready.set()

    async def advertise_periodically(self) -> None:
        """Periodically broadcast advertisements, each mesh at its own ``advertisement_interval``.

        First advertisement goes out immediately to trigger node registration,
        which a pack may need before it can decide the word. Subsequent
        advertisements block until signal_advertise_ready() is called. A changed
        status word goes out at once on every mesh: it is every node's.
        """
        # Bootstrap: send one advertisement immediately so nodes can register.
        # This carries the provider's seeded word: the last word broadcast
        # before the restart, or 0x0000 when there is none.
        await self.advertise_once()

        # Block recurring advertisements until the gate opens, but FAIL OPEN
        # after a bounded timeout: a hung start must not strand discovery
        # forever. Safe because the provider was seeded with the last word
        # broadcast; mirrors the recurring-loop wait_for below.
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(
                self._advertise_ready.wait(),
                timeout=self._config["advertise_ready_timeout_sec"],
            )

        # When each mesh is next due, kept here rather than read off the
        # sweep's last send: a send that fails still waits a full interval.
        due = {sweep.id: monotonic() + sweep.tuning["advertisement_interval"] for sweep in self.sweeps.values()}
        while True:
            wait = max(0.0, min(due.values()) - monotonic()) if due else ADVERTISEMENT_IDLE_SEC
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._broadcast_flag_changed.wait(), timeout=wait)
            # Read the flag, not how the wait ended: a change made while a timed-out
            # wait is being cancelled leaves it set and the wait reporting a timeout.
            changed = self._broadcast_flag_changed.is_set()
            self._broadcast_flag_changed.clear()
            now = monotonic()
            sending = [s for s in self.sweeps.values() if changed or due.get(s.id, now) <= now]
            for sweep in sending:
                due[sweep.id] = now + sweep.tuning["advertisement_interval"]
            if sending:
                await self.advertise_once(sending)

    def _note_fget_failure(self, node_twin: TransportNodeProxy) -> None:
        """Count one failed full-property read and (re-)arm the fget cooldown.

        Called from both failure branches of :meth:`poll_node` (timeout and
        generic exception) whenever the poll that failed carried the ``fget``
        verb.

        Two separate concerns share the threshold and must stay apart: the
        cooldown must re-arm on **every** crossing, while the ErrorStore record
        must fire **once** per unresponsive episode. If one flag
        (`fget_unresponsive_logged`) gated both, a node that never recovers
        would arm its 300 s window exactly once in its whole lifetime — after
        that window expired, the verb decision would see
        ``fget_on_cooldown() is False`` forever and every subsequent cycle would
        send another full-refresh retransmit ladder. Re-arming while the previous window is still open would
        also be wrong: it would extend the backoff indefinitely on the retry
        that the expiry itself invited.

        Both fields still clear together on a successful full read, so a node
        that comes back gets a fresh count, a fresh window, and one new record
        the next time it goes bad.
        """
        node_twin.fget_fail_count += 1
        tuning = self.sweep_of(node_twin).tuning
        if node_twin.fget_fail_count < tuning["fget_max_retries"]:
            return
        if node_twin.fget_on_cooldown():
            return

        node_twin.fget_cooldown_until_monotonic = monotonic() + tuning["fget_cooldown_sec"]
        if node_twin.fget_unresponsive_logged:
            return
        node_twin.fget_unresponsive_logged = True

        error_store = get_error_store()
        if error_store is not None:
            error_store.record(
                ErrorRecord(
                    timestamp=epoch(),
                    error_code="fget_not_responding",
                    severity=Severity.MEDIUM,
                    component="mesh.poll",
                    message=(
                        f"Node {node_twin.mac} not responding properly: "
                        f"failed to return full state in "
                        f"{node_twin.fget_fail_count} fget attempts"
                    ),
                    context={
                        "node": str(node_twin.mac),
                        "fget_fail_count": node_twin.fget_fail_count,
                    },
                )
            )

    @track_poll_performance
    async def poll_node(  # noqa: C901 -- the poll's boundary: one handler per failure class
        self,
        node_twin: TransportNodeProxy,
        *,
        full_get: bool = False,
        from_sweep: bool = False,
        targets: Mapping[str, list[str]] | None = None,
    ) -> dict[str, Any] | None:
        """Poll a single node with timeout and better error handling.

        Ensures CoAP requests are properly cancelled on timeout to prevent
        lingering retries that could corrupt the aiocoap context.

        Args:
            node_twin: The digital twin to poll.
            full_get: If True, send ``fget`` instead of ``get`` so the
                device returns all current property values (not just
                those that changed since the last poll).
            from_sweep: True only for the periodic fleet sweep. Records this
                attempt as the node's place in the cycle, which the next-poll
                estimate anchors on. The expedited (post-write) path leaves it
                False so delivering a user's change immediately does not read
                as the device having been rescheduled.
            targets: ``{feature_name: [property_name, ...]}`` that THIS poll's
                ``get`` must carry regardless of deadband. Joined with the
                node's queued on-demand reads under the node lock, so a
                concurrent poll for the same node cannot take them: a caller
                that passed targets and got an answer got an answer that
                carried them. Exclusive with ``full_get``.

        Raises:
            ValueError: both ``full_get`` and ``targets`` were given.
            RuntimeError: ``targets`` given but no OnDemandReadQueue was
                composed — a wiring error, not a runtime condition.
        """
        if full_get and targets:
            raise ValueError("poll_node: a full get already carries every property; drop targets")
        if targets and self._on_demand_read_queue is None:
            raise RuntimeError("poll_node: targets need an OnDemandReadQueue; none was composed")
        # Per-node serialization: poll_all_once and the expedited loop can both
        # target this node concurrently. aiocoap NSTART=1 already serializes
        # the wire per peer, but without this lock the second poll's
        # rpc_timeout clock starts while its request is queued behind the
        # first exchange's slot — its budget is consumed in the queue and it
        # records a spurious failed poll for a request that never got airtime
        # (one slow event double-counted). The node lock is acquired BEFORE
        # the global semaphore so waiting on a busy node doesn't burn one of
        # the mesh's concurrency slots. Ordering is deadlock-free: a task
        # holds at most one node lock and only acquires the semaphore while
        # holding it. See tests/integration/mesh/test_same_node_serialization.py.
        sweep = self.sweep_of(node_twin)
        async with node_twin.poll_lock, sweep.poll_semaphore:
            log.debug(f"Polling {node_twin.mac} at {node_twin.uri}")
            if self._poll_is_suppressed(node_twin):
                return None
            # `needs_full_get` (domain reclassification) and `needs_full_read`
            # (transport) are folded into the verb decision at the call site in
            # poll_all_once, gated by fget_on_cooldown().

            node_twin.record_poll_attempt(from_sweep=from_sweep)
            request = self._build_poll(node_twin, sweep, full_get=full_get, targets=targets)

            # Everything after the RPC returns is ingestion, not transport. The
            # two fail for different reasons and want different accounting, and
            # the exception handler below cannot otherwise tell them apart.
            rpc_answered = False
            # The drained force-read batch (names, latency in ms), once answered.
            forced: tuple[dict[str, list[str]], float] | None = None

            try:
                # Helper owns task lifecycle: create_task + wait_for + cancel-on-timeout.
                result = await self._send_poll_rpc(
                    node_twin, request.verb, request.args, request.rpc_timeout, probe=request.probe, timing=sweep.timing
                )
                rpc_answered = True

                recovered = node_twin.record_successful_response()
                if recovered:
                    self._notify_status_change(node_twin.mac, ConnectionStatus.OFFLINE, ConnectionStatus.ONLINE)

                if request.drained_read is not None:
                    drained = request.drained_read
                    forced = (drained.names, (monotonic() - drained.enqueued_monotonic) * 1000.0)

                # Clear any stuck state now that the node responded.
                self._node_stuck_monitor.on_successful_poll(node_twin.mac)

                if isinstance(result, dict):
                    await self._take_answer(node_twin, sweep, request, result, full_get=full_get, forced=forced)
                else:
                    log.warning(f"Unexpected response format from {node_twin.uri}: {result}")

            except TimeoutError:
                # send_rpc_with_timeout already cancelled the inner task and
                # drained it, freeing the NSTART=1 slot before re-raising.
                # Accepted diag-only leakage: record_poll_attempt already ran, so
                # PollTracer's poll-vs-response counters see a derived "failure".
                if self._failure_is_expected(node_twin, "timeout"):
                    return None
                self._count_timeout(node_twin, sweep, request, full_get=full_get)

            except asyncio.CancelledError:
                # send_rpc_with_timeout's finally clause cancels and drains
                # the inner task before this exception propagates.
                raise  # Re-raise to propagate cancellation

            except Exception as e:  # noqa: BLE001 -- the poll's boundary: each failure is classified and recorded below
                # The node answered and something afterwards went wrong. That is
                # an ingestion fault, not a transport one, and running it through
                # the connectivity accounting below would let a node read
                # *online* indefinitely while every response it sent was
                # discarded: record_successful_response() has already zeroed
                # failed_polls by this point, so the offline threshold is
                # unreachable no matter how long the condition lasts.
                if rpc_answered:
                    self._record_ingest_failure(node_twin, e, request.verb, full=full_get, forced=forced)
                    return None
                # Imported here for the reason _send_poll_rpc gives.
                from src.core.devices.exceptions import MeshNodeRpcError

                if isinstance(e, MeshNodeRpcError):
                    # The node answered, so the route to it is there.
                    sweep.cycle_no_route[node_twin.mac] = False
                    self._record_refused_poll(node_twin, e, request.verb, request.pending_data, full=full_get)
                    return None

                # send_rpc_with_timeout's finally clause cancels and drains
                # the inner task before this exception propagates.
                # Suppress multi-line traceback on this hot path (fires for
                # every offline-node retry); the structured ErrorStore record
                # preserves full diagnostic detail via /api/v1/diag/errors.
                # Accepted diag-only leakage: record_poll_attempt already ran, so
                # PollTracer's poll-vs-response counters see a derived "failure".
                if self._failure_is_expected(node_twin, type(e).__name__):
                    return None
                self._count_error(node_twin, sweep, request, e, full_get=full_get)

            else:
                return cast("dict[str, Any] | None", result)

        return None

    def _poll_is_suppressed(self, node_twin: TransportNodeProxy) -> bool:
        """Whether the node's expected-down window skips this poll; an expired window is cleared here."""
        # Skip silently only while the two-clock window is
        # in its suppression phase (skip_from <= now < deadline). An armed
        # window whose skip_from is still in the future polls normally, so
        # the node stays observable through its reboot countdown. No
        # failure counters, no errno classification, no fleet-timeout
        # contribution while skipped. The window clears on rejoin
        # or below on first poll after expiry-without-rejoin.
        if self._node_registry is not None:
            _domain_node = self._node_registry.get(node_twin.mac)
            if _domain_node is not None:
                if _domain_node.is_poll_suppressed():
                    _status = _domain_node.expected_down_status()
                    log.debug(
                        "Skipping poll for %s — expected-down (cause=%s)",
                        node_twin.mac,
                        _status.cause if _status is not None else "unknown",
                    )
                    return True
                _status = _domain_node.expected_down_status()
                if _status is not None and _status.is_expired(epoch()):
                    # Expiry without a rejoin means the node did not come
                    # back as planned, so say so. Warn once and clear so the
                    # stale status can't linger.
                    log.warning(
                        "Node %s expected-down window expired without rejoin (cause=%s) — resuming polls",
                        node_twin.mac,
                        _status.cause,
                    )
                    _domain_node.clear_expected_down()
        return False

    def _build_poll(
        self,
        node_twin: TransportNodeProxy,
        sweep: MeshSweep,
        *,
        full_get: bool,
        targets: Mapping[str, list[str]] | None,
    ) -> _PollRequest:
        """Build one poll of the node: its verb, its arguments (writes, forced reads, the ack) and its budget."""
        # Use dynamic config values. The transport never gives up on a poll
        # before its own CoAP budget has run out, so the configured value is
        # a floor it raises; the node carries the deadline actually in force.
        tuning = sweep.tuning
        rpc_timeout = tuning["rpc_timeout"]
        # An offline node has no round trip to time against and is retried
        # on its own interval: the transport probes it with one frame and
        # the long wait.
        probe = node_twin.status is ConnectionStatus.OFFLINE
        rpc_verb = "fget" if full_get else "get"
        attempt_timeout = self.rpc.attempt_timeout(
            node_twin.uri, rpc_timeout, rpc_verb, probe=probe, timing=sweep.timing
        )
        max_failed_polls = tuning["max_failed_polls"]
        # Carry the live cadence on the node so a reader can say when the
        # next poll is due. Stamped per attempt because all three values are
        # runtime-editable config, not constants.
        node_twin.apply_poll_schedule(
            max_failed_polls=max_failed_polls,
            poll_interval_sec=tuning["polling_interval"],
            offline_retry_interval_sec=tuning["offline_timeout"],
            rpc_timeout_sec=attempt_timeout,
        )

        # Prepare RPC arguments. With the diff acknowledgement the shape is
        # unconditionally three elements — see build_poll_args for why the
        # empty desired map must be {} while the empty ack may (and must) be null.
        # Detached mode: suppress desired-state push while still polling.
        pending_data = {} if node_twin.is_detached else node_twin._sync_manager.get_pending_desired_data()
        ondemand_targets: dict[int, list[int]] | None = None
        drained_read = None
        if not full_get and self._on_demand_read_queue is not None:
            # Explicit targets join the node's queued batch here, under the
            # node lock, and are drained in the same breath. Enqueued any
            # earlier they would sit in a bag shared by every poller of this
            # node, and the sweep or expedited poll already waiting on the
            # lock would drain them first — destructively, so a timeout on
            # that poll would lose them and ours would go out as a plain
            # deadband get.
            if targets:
                self._on_demand_read_queue.enqueue(node_twin.mac, targets)
            drained_read = self._on_demand_read_queue.drain(node_twin.mac)
            ondemand_targets = drained_read.wire if drained_read else None

        # In the node's pack: a key it would read as another set is held back.
        desired_data_int_keys: dict[int, dict[int, Any]] = {}
        if pending_data:
            twin = self._prior_feature_data(node_twin.mac)
            desired_data_int_keys = encode_outbound(
                pending_data,
                prior_state=twin,
                schema=node_schema({}, twin, self.learned_sets, self._learned_built),
            )
        # The log reader's check rides the targets on the wire only: it is
        # not an on-demand read, so it records no forced-read event.
        log_targets = (
            self.log_reader.extra_targets(node_twin.mac) if self.log_reader is not None and not full_get else None
        )
        wire_targets = ondemand_targets
        if log_targets:
            wire_targets = {k: list(v) for k, v in (ondemand_targets or {}).items()}
            for fkey, pkeys in log_targets.items():
                wire_targets[fkey] = sorted(set(wire_targets.get(fkey, [])) | set(pkeys))
        rpc_args = build_poll_args(desired_data_int_keys, wire_targets, node_twin.last_decoded_seq)

        if pending_data:
            log.debug(f"📤 Sending desired props to {node_twin.mac}: {pending_data}")
        if ondemand_targets:
            log.info(f"🎯 Force-reporting targets for {node_twin.mac}: {ondemand_targets}")

        node_twin.last_poll_was_full_read = full_get
        if full_get:
            # Recorded before the RPC so the reason survives a timeout.
            # Only two values, and only gateway-initiated ones: a node that
            # has never answered us is a first contact, anything else is a
            # baseline this gateway decided it wanted. A full-SHAPED
            # response on a plain get has node-side causes (boot, the
            # overflow redirect) that are not inferable here, so they are
            # deliberately absent rather than guessed at.
            node_twin.last_full_read_reason = "first_contact" if node_twin.response_count == 0 else "gateway_requested"
            # INFO, not WARNING: an fget is an expected lifecycle event
            # (commission / reconnect / reclassification baseline), not an
            # error. journald maps gateway-server stderr at WARNING+ to
            # ERROR, so logging this routine event at WARNING inflated the
            # cloud error rate.
            log.info(f"🔄 Full property refresh (fget) for {node_twin.mac}")

        return _PollRequest(
            verb=rpc_verb,
            args=rpc_args,
            rpc_timeout=rpc_timeout,
            attempt_timeout=attempt_timeout,
            probe=probe,
            max_failed_polls=max_failed_polls,
            pending_data=pending_data,
            drained_read=drained_read,
            ondemand_targets=ondemand_targets,
        )

    async def _take_answer(
        self,
        node_twin: TransportNodeProxy,
        sweep: MeshSweep,
        request: _PollRequest,
        result: dict[str, Any],
        *,
        full_get: bool,
        forced: tuple[dict[str, list[str]], float] | None,
    ) -> None:
        """Take a node's answer to a poll: decode it, settle the delivered writes, ingest it, then ack it.

        An error here is an ingest fault, not a transport one; it reaches
        ``poll_node``'s handler, which records it as such.
        """
        # Per-key tolerant decode: unknown property keys (newer
        # firmware adding a property, or stale firmware emitting a
        # since-retired one) are skipped and named in decode_errors;
        # every known key in the same feature set still decodes and
        # flows to observers. Keys are unique and never reused
        # (features_desc.py), so known keys are always trustworthy.
        prior = self._prior_feature_data(node_twin.mac)
        decoded, decode_errors, coercion_failures = decode_inbound_partial(
            result,
            prior_state=prior,
            schema=node_schema(result, prior, self.learned_sets, self._learned_built),
        )

        # Take the report sequence out before anything else
        # sees the payload. It is transport bookkeeping and changes
        # on every response by design, so leaving it in would make
        # every idle poll look like a state change to the twin.
        decoded, report_seq = strip_report_seq(decoded)
        # The log's sequence goes to the log reader, never the twin.
        decoded, log_seq = strip_log_seq(decoded)
        # This never changes what we send. A response that decoded
        # cleanly but carried no sequence is from firmware without the
        # diff acknowledgement; one that carries it again (a node
        # updated in place) re-latches. Timeouts and garbled responses
        # never reach here, so they cannot mislatch.
        node_twin.ack_supported = report_seq is not None

        # Observability: when this poll drained force-read
        # targets, log the values that came back (filtered to just
        # those props) so a tail_log shows enqueue → drain → fresh.
        drained_values = project_drained_values(decoded, request.ondemand_targets)
        if drained_values:
            log.info("✅ force-read returned for %s: %s", node_twin.mac, drained_values)

        # fget payload-size monitoring.
        # cbor2.dumps(result) approximates the wire payload size.
        fget_monitor = getattr(self, "_fget_payload_monitor", None)
        if fget_monitor is not None:
            try:
                import cbor2 as _cbor2

                fget_monitor.on_payload_decoded(
                    str(node_twin.mac),
                    len(_cbor2.dumps(result)),
                )
            except Exception:  # noqa: BLE001, S110 -- telemetry must never block polling
                pass

        # Skipped unknown keys go to the ErrorStore. Only the unknown keys
        # are skipped: every known property in the same feature set still
        # reaches the digital twin below.
        if decode_errors:
            self._record_decode_errors(node_twin.mac, decode_errors)
        # A known property whose value would not coerce is a
        # different signal from an unknown key (a bad value, not
        # version skew), so it gets its own error code. Every
        # sibling property still reaches the twin below.
        if coercion_failures:
            self._record_coercion_failures(node_twin.mac, coercion_failures)

        # Digital Twin Framework: Update property sync states
        if request.pending_data:
            self._settle_delivered_writes(node_twin, request.pending_data)

        # A report can be evidence of a reboot to come (a download
        # in progress).
        if self._expected_down is not None:
            try:
                self._expected_down.on_report(node_twin.mac, decoded)
            except Exception:  # noqa: BLE001
                log.warning("OTA pct refresh failed for %s", node_twin.mac, exc_info=True)

        # The devices context ingests the poll into its aggregates
        # (the transport does not mutate domain state).
        ingested = self._ingest(node_twin, decoded, full=full_get, forced=forced)
        if ingested:
            node_twin.last_ingested_at = epoch()
            node_twin.consecutive_ingest_failures = 0

        # Ack gate: only now, with the payload proven all the
        # way through ingestion, is it honest to tell the node we
        # have this report — the node releases its retained changes
        # on our word, so acking something we dropped loses it for
        # good.
        #
        # A payload emptied by the strip still acks. There is
        # nothing to ingest, but the node's sequence bit is exactly
        # what it is waiting to have acknowledged; withholding on
        # "no data" would livelock the two of us at one report per
        # poll, forever.
        self._advance_ack(node_twin, report_seq if ingested else None)
        if log_seq is not None and self.log_reader is not None:
            await self._read_node_log(node_twin, sweep, log_seq, decoded, request.rpc_timeout)
        if full_get:
            node_twin.needs_full_read = False  # full baseline recorded; revert to differential
            node_twin.fget_fail_count = 0
            node_twin.fget_cooldown_until_monotonic = 0.0
            node_twin.fget_unresponsive_logged = False
            node_twin.last_full_read_at = epoch()

    @staticmethod
    def _record_decode_errors(mac: str, decode_errors: Mapping[Any, str]) -> None:
        """Record a poll's skipped unknown keys, so they surface via the errors / error_stats / error_rate API."""
        error_store = get_error_store()
        if error_store is not None:
            for fkey, msg in decode_errors.items():
                error_store.record(
                    ErrorRecord(
                        timestamp=epoch(),
                        error_code="schema_mismatch",
                        severity=Severity.MEDIUM,
                        component="mesh.codec",
                        message=f"Node {mac}: {msg}",
                        context={"node": str(mac), "feature_key": fkey},
                    )
                )

    def _settle_delivered_writes(self, node_twin: TransportNodeProxy, pending_data: dict[str, Any]) -> None:
        """Mark the writes a poll carried as delivered, and hand them to the expected-down rules."""
        # RPC succeeded — device acknowledged receipt. Mark synced.
        # Pass the snapshot of what was actually sent so properties
        # overwritten during the RPC aren't incorrectly marked delivered.
        node_twin._sync_manager.mark_properties_delivered(pending_data)
        # The expected-down rules read the SAME delivered
        # snapshot, so they never act on an undelivered write.
        # Best-effort: must never fail the poll.
        if self._expected_down is not None:
            try:
                self._expected_down.on_writes_delivered(node_twin, pending_data)
            except Exception:  # noqa: BLE001
                log.warning(
                    "trigger-delivery hook failed for %s; window/marker not armed",
                    node_twin.mac,
                    exc_info=True,
                )

    @staticmethod
    def _advance_ack(node_twin: TransportNodeProxy, report_seq: Any) -> None:
        """Acknowledge ``report_seq`` on the next poll; None (no sequence, or not ingested) acknowledges nothing new."""
        if report_seq is not None:
            advanced = report_seq != node_twin.last_decoded_seq
            node_twin.last_decoded_seq = report_seq
            if advanced:
                node_twin.last_ack_advanced_at = epoch()
                node_twin.polls_since_ack_advanced = 0
            else:
                node_twin.polls_since_ack_advanced += 1
        else:
            node_twin.polls_since_ack_advanced += 1

    def _count_timeout(
        self, node_twin: TransportNodeProxy, sweep: MeshSweep, request: _PollRequest, *, full_get: bool
    ) -> None:
        """Count a poll the node did not answer in time: its miss, its one-shots' verdict, and any offline turn."""
        sweep.cycle_no_route[node_twin.mac] = False

        # While the node's mesh is stalled, per-node timeouts are expected:
        # log at INFO to avoid burying the cycle summary lines. First
        # occurrence is WARNING.
        timeout_log = log.info if sweep.consecutive_all_timeout_cycles > 0 else log.warning
        timeout_log(
            f"⏱️  Timeout polling {node_twin.mac} after {request.attempt_timeout}s "
            f"(consecutive: {node_twin.failed_polls}, "
            f"{sweep.id} stall cycle: {sweep.consecutive_all_timeout_cycles})"
        )
        self._poll_failure_log.append(
            {
                "ts": epoch(),
                "node": node_twin.mac,
                "mesh": sweep.id,
                "reason": "timeout",
                "consecutive": node_twin.failed_polls,
                "stall_cycle": sweep.consecutive_all_timeout_cycles,
            }
        )
        transitioned = node_twin.record_failed_poll(request.max_failed_polls)

        # One poll, thumbs up or thumbs down. A one-shot in flight
        # has just missed its window, and the node needs several more
        # missed polls before it is even called OFFLINE — waiting for
        # that leaves an operator watching a control that says nothing
        # about a command whose whole meaning was "now".
        node_twin._sync_manager.fail_one_shots_after_missed_poll()

        # fget-failure cooldown
        if full_get:
            self._note_fget_failure(node_twin)

        # Digital Twin Framework: Mark properties as offline if node went offline
        # and notify observers so node snapshot is refreshed
        if node_twin.status == ConnectionStatus.OFFLINE:
            node_twin._sync_manager.mark_properties_offline()
        # A missed poll is a state change in its own right: the miss
        # count is what the freshness widget colors on, and it must move
        # while the node is still nominally ONLINE (1/3, 2/3), not only
        # once the offline verdict lands. The view-model cache emits only
        # on a real diff, so a repeat with an unchanged count is dropped
        # downstream rather than becoming a patch storm.
        self._ingest(node_twin, full=full_get)
        if transitioned:
            self._notify_status_change(node_twin.mac, ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)
            # Diagnosability: one structured record per offline episode,
            # gated on the transition (NOT per failed poll) so a fleet-wide
            # outage can't churn the bounded ErrorStore ring buffer. Carries
            # the join keys an investigation needs: node, verb, consecutive.
            _offline_store = get_error_store()
            if _offline_store is not None:
                _offline_store.record(
                    ErrorRecord(
                        timestamp=epoch(),
                        error_code="node_offline_timeout",
                        severity=Severity.MEDIUM,
                        component="mesh.poll",
                        message=f"Node {node_twin.mac} went OFFLINE after a poll timeout (verb={request.verb})",
                        context={
                            "node": str(node_twin.mac),
                            "verb": request.verb,
                            "consecutive": node_twin.failed_polls,
                        },
                    )
                )

    def _count_error(
        self, node_twin: TransportNodeProxy, sweep: MeshSweep, request: _PollRequest, e: Exception, *, full_get: bool
    ) -> None:
        """Count a poll that failed in the transport: its errno, its miss, its one-shots' verdict, any offline turn."""
        log.error(  # noqa: TRY400 — deliberately suppress traceback on hot path
            "❌ Error polling node at %s: %s",
            node_twin.uri,
            type(e).__name__,
        )

        # Detect stuck-transport errnos via __cause__ walk. Necessary
        # because aiocoap wraps OSError in NetworkError whose __str__
        # strips the errno; the historical substring match never fired.
        stuck_errno = stuck_transport_errno(e)
        sweep.cycle_no_route[node_twin.mac] = stuck_errno in NO_ROUTE_ERRNOS
        if stuck_errno is not None:
            sym = _errno.errorcode.get(stuck_errno, str(stuck_errno))
            self._poll_failure_log.append(
                {
                    "ts": epoch(),
                    "node": node_twin.mac,
                    "reason": "stuck_transport",
                    "errno": stuck_errno,
                    "errno_symbol": sym,
                }
            )

            # The errno is a fact about this node; the node's own
            # offline path answers it. What it can also be is the
            # trace of an ICMPv6 error that killed the shared reader,
            # and that is checked on the socket itself.
            self._arm_fast_recvq_check(node_twin.mac)
            self._record_stuck_transport(node_twin.mac, stuck_errno, sym)
        else:
            error_str = str(e)
            self._poll_failure_log.append(
                {"ts": epoch(), "node": node_twin.mac, "reason": "error", "detail": error_str[:200]}
            )

        transitioned = node_twin.record_failed_poll(request.max_failed_polls)

        # Same as the timeout branch: a poll that errored delivered
        # nothing, so any one-shot riding it gets its verdict now.
        node_twin._sync_manager.fail_one_shots_after_missed_poll()

        # fget-failure cooldown — same logic as TimeoutError branch
        if full_get:
            self._note_fget_failure(node_twin)

        # Digital Twin Framework: Mark properties as offline if node went offline
        # and notify observers so node snapshot is refreshed
        if node_twin.status == ConnectionStatus.OFFLINE:
            node_twin._sync_manager.mark_properties_offline()
        # A missed poll is a state change in its own right: the miss
        # count is what the freshness widget colors on, and it must move
        # while the node is still nominally ONLINE (1/3, 2/3), not only
        # once the offline verdict lands. The view-model cache emits only
        # on a real diff, so a repeat with an unchanged count is dropped
        # downstream rather than becoming a patch storm.
        self._ingest(node_twin, full=full_get)
        if transitioned:
            self._notify_status_change(node_twin.mac, ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)
            # Diagnosability: record the non-stuck offline cause. The
            # stuck-errno branches above already emit their own richer
            # records, so only handle stuck_errno is None here — which is
            # exactly where ConRetransmitsExceeded (the lost-ACK signature)
            # lands. record_exception captures the traceback; gated on the
            # transition so it's one record per offline episode.
            if stuck_errno is None:
                _offline_store = get_error_store()
                if _offline_store is not None:
                    _offline_store.record_exception(
                        e,
                        component="mesh.poll",
                        error_code="node_offline_error",
                        severity=Severity.MEDIUM,
                        context={
                            "node": str(node_twin.mac),
                            "verb": request.verb,
                            "consecutive": node_twin.failed_polls,
                            "exc_type": type(e).__name__,
                        },
                    )

    async def _read_node_log(
        self, node_twin: TransportNodeProxy, sweep: MeshSweep, log_seq: int, decoded: dict[str, Any], rpc_timeout: float
    ) -> None:
        """A poll brought ``node.logSeq``: the log reader's ``lget``, in this poll's slot."""
        assert self.log_reader is not None
        node_props = decoded.get(NODE_SET)
        uptime = node_props.get("uptime") if isinstance(node_props, dict) else None

        async def send_lget(args: list[Any]) -> Any:
            return await self.rpc.send_rpc_with_timeout(
                node_twin.uri, "lget", args, timeout=rpc_timeout, timing=sweep.timing
            )

        await self.log_reader.on_log_seq(node_twin.mac, log_seq, uptime if isinstance(uptime, int) else None, send_lget)

    def request_expedited_poll(self, mac: str) -> bool:
        """Request expedited poll for a node, bypassing normal poll cycle.

        Adds the MAC to the pending set and signals the dedicated expedited
        poll loop to wake immediately. The set deduplicates automatically
        (multiple property writes before the loop drains = one poll).

        Args:
            mac: MAC address of the node to poll

        Returns:
            True if the poll was queued, False if node is unknown
        """
        if mac not in self.registered_nodes:
            log.warning(f"Cannot expedite poll for unknown node: {mac}")
            return False
        self._expedited_pending.add(mac)
        self._expedited_event.set()
        log.info(f"🚀 Expedited poll requested for {mac}")
        return True

    def _is_poll_suppressed(self, mac: str) -> bool:
        """Whether this node is inside an expected-reboot window.

        Such a node is still polled -- the sweep does not skip it -- but a
        silence from it is not evidence of anything, so it is left out of both
        halves of the cycle tally.
        """
        domain_node = self._node_registry.get(mac) if self._node_registry is not None else None
        return domain_node is not None and domain_node.is_poll_suppressed()

    def sweep_of(self, node_twin: TransportNodeProxy) -> MeshSweep:
        """The sweep of the mesh ``node_twin`` is on."""
        return self.sweeps[node_twin.mesh_id]

    def nodes_on(self, mesh_id: str) -> list[TransportNodeProxy]:
        """The registered nodes on mesh ``mesh_id``."""
        return [n for n in self.registered_nodes.values() if n.mesh_id == mesh_id]

    async def poll_all_once(self) -> None:
        """Run one poll cycle on every mesh, the meshes concurrently."""
        await asyncio.gather(*(self.poll_mesh_once(sweep) for sweep in self.sweeps.values()))

    async def poll_mesh_once(self, sweep: MeshSweep) -> None:
        """Execute a single poll cycle across one mesh's registered nodes.

        Separates online and offline nodes, polls all eligible ones
        concurrently, and records the cycle. Expedited polls are handled by
        the dedicated _expedited_poll_loop().

        The performance monitor's window is the gateway's, every mesh's polls
        in one; whichever mesh's cycle finds it due closes it. Every reader of
        poll windows (the multicast guardrails, the mesh trends, the mesh
        stats) has only closed windows to read.
        """
        if self.performance_monitor and self.performance_monitor.should_write_stats():
            self.performance_monitor.write_stats()
        offline_timeout = sweep.tuning["offline_timeout"]
        # Offline retries come in two kinds. A node that registered since its
        # last attempt is the likeliest of all to answer, so it goes ahead of
        # the online nodes, and the poll it gets is still a one-frame probe.
        # The rest, mostly nodes that have been silent for a long time, go
        # after them, so that probes to dead nodes do not hold the concurrency
        # slots the announced ones need. retry_due is read here, before the
        # poll clears it.
        registered_retries = []
        online_nodes = []
        other_offline_retries = []
        for node_twin in self.nodes_on(sweep.id):
            if node_twin.poll_lock.locked():
                # Already being polled: a straggler from an earlier
                # sweep or an out-of-band poll. Its answer lands either
                # way, and queueing on its lock would hand this sweep
                # that poll's duration.
                continue
            if node_twin.status == ConnectionStatus.ONLINE:
                online_nodes.append(node_twin)
            elif node_twin.status == ConnectionStatus.OFFLINE:
                if node_twin.should_retry_offline(offline_timeout):
                    if node_twin.retry_due:
                        log.info(f"🔄 Retrying offline node {node_twin.mac} (registered; polled first)")
                        registered_retries.append(node_twin)
                    else:
                        log.info(f"🔄 Retrying offline node {node_twin.mac}")
                        other_offline_retries.append(node_twin)
                else:
                    retry_in = offline_timeout - duration_since_monotonic(node_twin.last_poll_attempt_monotonic)
                    log.debug(f"⏭️  Skipping offline node {node_twin.mac} (retry in {retry_in:.0f}s)")

        nodes_to_poll = registered_retries + online_nodes + other_offline_retries
        if nodes_to_poll:
            log.debug(f"Polling {len(nodes_to_poll)} registered nodes on {sweep.id}...")
            pre_counts = sweep.begin_cycle(nodes_to_poll)

            # Verb decision is centralized here under the cooldown gate.
            # Two independent flags can request an fget:
            #   - TransportNodeProxy.needs_full_read (transport): new-node baseline,
            #     reconnect baseline, device-delete arming, auto-commission gate.
            #   - Node.needs_full_get (domain): re-registration reclassification —
            #     accumulator must REPLACE (not union) on the next merge, so it
            #     needs all feature sets.
            # The cooldown gate (fget_on_cooldown()) is authoritative: while an
            # unresponsive node is in backoff, both flags are suppressed at this
            # call site so we don't hammer it with retries.
            sweep_started = monotonic()
            poll_tasks: dict[asyncio.Task[Any], TransportNodeProxy] = {}
            for node_twin in nodes_to_poll:
                _domain_node = self._node_registry.get(node_twin.mac) if self._node_registry is not None else None
                full_get = (
                    node_twin.needs_full_read or (_domain_node is not None and _domain_node.needs_full_get)
                ) and not node_twin.fget_on_cooldown()
                task = asyncio.create_task(self.poll_node(node_twin, full_get=full_get, from_sweep=True))
                task.add_done_callback(_log_escaped_poll_error)
                poll_tasks[task] = node_twin
            await self._await_sweep(poll_tasks, sweep_started, sweep.timing.probe_wait_sec + SWEEP_STRAGGLER_MARGIN_SEC)

            if sweep.end_cycle(nodes_to_poll, pre_counts, self._is_poll_suppressed):
                self._last_any_node_success_monotonic = sweep.last_success_monotonic

        # Record completion of this poll cycle (unconditional — acts as heartbeat)
        sweep.last_poll_cycle_time = epoch()

    async def _await_sweep(
        self, poll_tasks: dict[asyncio.Task[Any], TransportNodeProxy], sweep_started: float, straggler_sec: float
    ) -> None:
        """Wait until every poll is done or every one still running is a straggler.

        A straggler is a poll that reached its node during this sweep and has
        been on the wire for more than ``straggler_sec``: the mesh's probe
        wait and SWEEP_STRAGGLER_MARGIN_SEC. A poll still queued
        for a concurrency slot is not one, however late: the sweep waits for it.
        Stragglers are handed to ``_sweep_stragglers`` and left to finish.
        """
        pending: set[asyncio.Task[Any]] = set(poll_tasks)
        try:
            while pending:
                _done, pending = await asyncio.wait(pending, timeout=SWEEP_WAIT_STEP_SEC)
                now_mono = monotonic()
                if pending and all(
                    sweep_started <= poll_tasks[task].last_poll_attempt_monotonic <= now_mono - straggler_sec
                    for task in pending
                ):
                    break
        except asyncio.CancelledError:
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.wait(pending)
            raise
        for task in pending:
            log.info(f"🐢 Sweep not waiting for {poll_tasks[task].mac} (on the wire > {straggler_sec:.0f}s)")
            self._sweep_stragglers.add(task)
            task.add_done_callback(self._sweep_stragglers.discard)

    async def _expedited_poll_loop(self) -> None:
        """Dedicated loop for immediate polling after user property changes.

        Runs as a background task alongside poll_nodes_periodically(). Awaits
        the _expedited_event, drains the pending set, and polls each node
        using the shared poll_semaphore. This ensures user-initiated property
        changes are dispatched within milliseconds, not seconds.
        """
        while True:
            await self._expedited_event.wait()
            self._expedited_event.clear()

            # Drain pending set (snapshot + clear is safe — single-threaded event loop)
            macs = self._expedited_pending.copy()
            self._expedited_pending.clear()

            if not macs:
                continue

            log.info(f"🚀 Expedited poll loop processing {len(macs)} node(s)")
            nodes = [self.registered_nodes[mac] for mac in macs if mac in self.registered_nodes]
            if nodes:
                poll_tasks = [self.poll_node(node) for node in nodes]
                await asyncio.gather(*poll_tasks, return_exceptions=True)

    async def _udp6_watchdog_loop(self) -> None:
        """Detects a dead UDP6 listener and restarts it in place.

        The sole trigger is ``udp_rpc.listener_dead``, which turns ``True``
        by the inner protocol's ``connection_lost`` (kernel-side socket
        death the caller would otherwise never see).

        Registration recency is deliberately not a trigger. Firmware
        registers once per advertisement-hash (``net_mon.c``) and then
        stays silent until the gateway restarts or the node reboots, so a
        healthy registered fleet sends zero registrations in steady state
        -- a staleness timer cannot distinguish a deaf listener from a
        quiet network, and cycled the listener every debounce interval
        indefinitely.

        Restarts are debounced by
        ``UDP6_WATCHDOG_MIN_RESTART_INTERVAL_SEC`` so a pathologically
        sick listener cannot consume this loop. Each restart records a
        HIGH-severity ``udp6_listener_restarted`` ErrorRecord so it
        surfaces on the diagnostic endpoints.
        """
        last_restart_at: float = 0.0

        while True:
            await asyncio.sleep(UDP6_WATCHDOG_INTERVAL_SEC)
            last_restart_at = await self._udp6_watchdog_check_once(last_restart_at)

    async def _udp6_watchdog_check_once(self, last_restart_at: float) -> float:
        """One watchdog tick: restart the listener iff the kernel flagged it dead.

        Returns the updated ``last_restart_at`` debounce anchor; the caller
        carries it between ticks.
        """
        if not self.udp_rpc.listener_dead:
            return last_restart_at

        # Debounce: don't restart again within the minimum interval.
        # Prevents a pathological listener from consuming the loop.
        if epoch() - last_restart_at < UDP6_WATCHDOG_MIN_RESTART_INTERVAL_SEC:
            return last_restart_at

        try:
            await self.udp_rpc.restart_listener()
            last_restart_at = epoch()
            error_store = get_error_store()
            if error_store is not None:
                error_store.record(
                    ErrorRecord(
                        timestamp=epoch(),
                        error_code="udp6_listener_restarted",
                        severity=Severity.HIGH,
                        component="mesh.udp6",
                        message="watchdog restarted UDP6 listener",
                    )
                )
        except Exception:
            log.exception("UDP6 watchdog restart failed")
        return last_restart_at

    def background_loops(self) -> list[tuple[str, Coroutine[Any, Any, None]]]:
        """The loops a running gateway needs, each with its task name.

        Advertising, polling, the expedited poll after a write, and the two
        socket watchdogs (the UDP6 listener's and the CoAP receive queue's).
        Whoever starts the gateway runs each as a supervised task.
        """
        return [
            ("mesh-advertise", self.advertise_periodically()),
            ("mesh-poll", self.poll_nodes_periodically()),
            ("mesh-expedited-poll", self._expedited_poll_loop()),
            ("mesh-udp6-watchdog", self._udp6_watchdog_loop()),
            ("mesh-recvq-watchdog", self._recvq_watchdog_loop()),
        ]

    async def poll_nodes_periodically(self) -> None:
        """Poll every mesh on its own interval, each in its own loop."""
        await asyncio.gather(*(self._poll_mesh_periodically(sweep) for sweep in self.sweeps.values()))

    async def _poll_mesh_periodically(self, sweep: MeshSweep) -> None:
        while True:
            # Re-measured every iteration: the period moves with the mesh's
            # size and health, and the interval is runtime-editable.
            self._stamp_cycle_period(sweep)
            await sleep(sweep.tuning["polling_interval"])
            await self.poll_mesh_once(sweep)

    def poll_status(self, mesh_id: str) -> PollCycle:
        """Mesh ``mesh_id``'s poll cycle: how many have answered, and when the next begins.

        Between sweeps these describe the cycle that just finished, which is
        what a countdown counts from. Once a cycle ends its tally is frozen, so
        a reply arriving out of band is not credited backwards to it.

        Raises:
            KeyError: For a mesh the gateway does not run.
        """
        sweep = self.sweeps[mesh_id]
        return sweep.poll_status(len(self.nodes_on(mesh_id)), self._is_poll_suppressed)

    def _stamp_cycle_period(self, sweep: MeshSweep) -> None:
        """Publish a mesh's measured cycle period to each of its nodes.

        Stamping it per node means a reader holding a node can answer "when
        next" without reaching back for gateway state.
        """
        nodes = self.nodes_on(sweep.id)
        period = sweep.measured_cycle_period(len(nodes))
        for node_twin in nodes:
            node_twin.stamp_cycle_period(period)

    def _record_stuck_transport(self, mac: str, stuck_errno: int, sym: str) -> None:
        """Record one node's stuck-transport errno against that node.

        A node newly stuck is a MEDIUM ``errno_<sym>`` record; one stuck past
        the monitor's threshold is a LOW ``node_stuck_await_rejoin``, because by
        then it is waiting out a firmware-side rejoin. Either way it stays
        node-scope. A monitor malfunction is logged and recorded as newly stuck.
        """
        try:
            awaiting_rejoin = self._node_stuck_monitor.on_stuck_errno(mac, stuck_errno)
        except Exception:  # noqa: BLE001
            log.warning("NodeStuckMonitor.on_stuck_errno raised for %s", mac, exc_info=True)
            awaiting_rejoin = False

        error_store = get_error_store()
        if not awaiting_rejoin:
            log.warning("🔧 Stuck CoAP transport for %s (%s/%s)", mac, sym, stuck_errno)
            if error_store is not None:
                error_store.record(
                    ErrorRecord(
                        timestamp=epoch(),
                        error_code=f"errno_{sym.lower()}",
                        severity=Severity.MEDIUM,
                        component="mesh.transport",
                        message=f"Stuck transport for {mac} ({sym}/{stuck_errno})",
                        context={"node": str(mac), "errno": stuck_errno},
                    )
                )
            return

        stuck_for = self._node_stuck_monitor.stuck_duration(mac) or 0.0
        log.info("Stuck-transport %s on %s for %.1fs; awaiting rejoin", sym, mac, stuck_for)
        if error_store is not None:
            error_store.record(
                ErrorRecord(
                    timestamp=epoch(),
                    error_code="node_stuck_await_rejoin",
                    severity=Severity.LOW,
                    component="mesh.transport",
                    message=f"node={mac} errno={sym} stuck_for_sec={int(stuck_for)}",
                    context={"node": str(mac), "errno": stuck_errno, "stuck_for_sec": int(stuck_for)},
                )
            )

    def set_tx_wedge_probe(self, probe: Callable[[], bool]) -> None:
        """Attach the TX-wedge detector's status probe (read by reset forensics)."""
        self._tx_wedge_probe = probe

    def _read_coap_recvq(self) -> int | None:
        """Sample the CoAP socket's kernel receive-queue depth in bytes.

        Returns None when the port is unknown (mock RPC in tests) or the
        /proc sampler is unavailable — treated as "no evidence" upstream.
        """
        port = getattr(self.rpc, "listen_port", None)
        if not isinstance(port, int) or port <= 0:
            return None
        return read_udp6_recvq_bytes(port)

    def cancel_pending_probes(self) -> list[asyncio.Task[Any]]:
        """Cancel the fire-and-forget tasks no loop owns; return them for the caller to await.

        Called from MeshService.stop(): the fast recvq probe (it sleeps ~10 s)
        and any sweep stragglers still on the wire. Without this a shutdown
        leaves orphans and asyncio prints "Task was destroyed but it is
        pending!" — noise that trains people to ignore that warning.
        """
        tasks = [*self._sweep_stragglers]
        if self._recvq_fast_task is not None:
            tasks.append(self._recvq_fast_task)
        self._recvq_fast_task = None
        live = [task for task in tasks if not task.done()]
        for task in live:
            task.cancel()
        return live

    def coap_reader_stalled(self) -> bool:
        """True when the CoAP receive queue is deep enough to mean a dead reader.

        Read by the TX-wedge detector to decide whether flat TxDuration plus a
        fleet stall is an RF fault or this one. A single sample against the
        watchdog's threshold is the right test here: the wedge detector only
        asks after ~60 s of flat transmit time, by which point a real reader
        death has long since piled the queue past the threshold, and there is
        no ambiguity left to resolve with a second sample.

        "No evidence" (no sampler, non-Linux host) is False — never claim a
        stall we cannot see, because that would silence a genuine wedge alarm.
        """
        depth = self._recvq_read_fn()
        return depth is not None and depth >= self._config["recvq_stall_threshold_bytes"]

    def _arm_fast_recvq_check(self, mac: str) -> None:
        """Schedule the one-shot post-ICMP reader check, if none is running.

        Armed by *any* stuck-transport errno, from any one node: one node's
        ICMPv6 error can break the shared *reader*, which no count of failing
        nodes can see. This check looks directly at the socket instead
        of reasoning about node counts.

        One probe at a time: a fleet-wide burst of errnos is exactly when this
        arms most often, and twenty concurrent probes would all reach the same
        conclusion about the same socket.
        """
        if self._recvq_fast_task is not None and not self._recvq_fast_task.done():
            return
        self._recvq_fast_armed_success_anchor = self._last_any_node_success_monotonic
        self._recvq_fast_probe.arm()
        try:
            self._recvq_fast_task = asyncio.create_task(self._fast_recvq_check(mac))
        except RuntimeError:
            # No running loop (unit tests driving poll_node directly). The
            # watchdog remains the backstop; this check is an optimisation.
            self._recvq_fast_task = None

    async def _fast_recvq_check(self, mac: str) -> None:
        """Two samples a few seconds after an ICMP error: is the reader dead?

        Fires a context reset only on both halves of the evidence:

        * the receive queue is non-empty and **growing** across the pair, and
        * **no node has answered** since the error was seen.

        Either alone is ordinary. A queue that grows while responses are still
        arriving is a busy socket; a quiet fleet with an empty queue is a
        radio problem, and resetting the CoAP context would not touch it (see
        the TX-wedge detector). Together they
        are the reader-death signature and nothing else.

        ``mac`` is carried for the record only, and deliberately not acted on:
        aiocoap attributes an ICMP error to whichever remote it happened to be
        sending to at that instant, so the node id here is timing-reliable and
        identity-unreliable. The recovery is fleet-wide anyway.
        """
        try:
            await sleep(self._config["recvq_fast_check_delay"])
            first = self._recvq_read_fn()
            self._recvq_fast_probe.observe(first)
            await sleep(self._config["recvq_fast_check_spacing"])
            second = self._recvq_read_fn()
            growing = self._recvq_fast_probe.observe(second)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — a probe must never break the poll loop
            log.warning("fast recvq check failed", exc_info=True)
            return

        if not growing:
            return
        if self._last_any_node_success_monotonic != self._recvq_fast_armed_success_anchor:
            return  # traffic is flowing; the queue growth is just load
        if self.context_reset_in_progress:
            return

        log.error(
            "🛑 CoAP receive queue growing (%s → %s bytes) with no node response since "
            "an ICMP error near %s — socket reader presumed dead; resetting context now",
            first,
            second,
            mac,
        )
        error_store = get_error_store()
        if error_store is not None:
            error_store.record(
                ErrorRecord(
                    timestamp=epoch(),
                    error_code="coap_recvq_growth",
                    severity=Severity.HIGH,
                    component="mesh.transport",
                    message=(
                        f"CoAP receive queue grew {first}→{second} bytes with no node "
                        f"response after a stuck-transport errno; reader presumed dead"
                    ),
                    context={
                        "recvq_first_bytes": first,
                        "recvq_second_bytes": second,
                        "errno_attributed_node": str(mac),
                    },
                )
            )

        await self._perform_context_reset("recvq_growth")

    async def _recvq_watchdog_loop(self) -> None:
        """Detects a dead CoAP socket reader and resets the context immediately.

        A dead reader shows as a receive queue that is above threshold and not
        draining across two consecutive samples (see recvq_watchdog.py).
        Detecting the fault itself instead of its downstream all-timeout
        symptom converts a multi-minute total outage into a blip.
        """
        while True:
            await asyncio.sleep(self._config["recvq_watchdog_interval"])
            await self._recvq_watchdog_check_once(self._recvq_read_fn())

    async def _recvq_watchdog_check_once(self, depth: int | None) -> None:
        """One watchdog tick: feed the stall rule and fire recovery on a stall.

        The queue signal is direct evidence the current context is dead, so
        the reset fires at once; ``recvq_min_fire_interval`` bounds its rate.
        """
        if self.context_reset_in_progress:
            self._recvq_detector.reset()
            return

        threshold = self._config["recvq_stall_threshold_bytes"]
        if not self._recvq_detector.observe(depth, threshold):
            return

        if (
            self._recvq_last_fire_monotonic > 0
            and duration_since_monotonic(self._recvq_last_fire_monotonic) < self._config["recvq_min_fire_interval"]
        ):
            return

        self._recvq_last_fire_monotonic = monotonic()
        self._recvq_detector.reset()

        log.error(
            "🛑 CoAP receive queue stalled at %d bytes (threshold %d) — "
            "socket reader presumed dead; resetting context now",
            depth,
            threshold,
        )
        error_store = get_error_store()
        if error_store is not None:
            error_store.record(
                ErrorRecord(
                    timestamp=epoch(),
                    error_code="coap_recvq_stall",
                    severity=Severity.HIGH,
                    component="mesh.transport",
                    message=(
                        f"CoAP receive queue stalled at {depth} bytes "
                        f"(threshold {threshold}); reader presumed dead — resetting context"
                    ),
                    context={"recvq_bytes": depth, "threshold_bytes": threshold},
                )
            )

        await self._perform_context_reset("recvq_stall")

    def _collect_reset_forensics(self) -> dict[str, Any]:
        """Snapshot transport symptoms before the reset destroys them.

        A recovery action that runs before diagnosis launders its own root
        cause — this bundle rides in the ``context_reset_started`` ErrorStore
        record and the reset-history entry so every reset carries its "why".
        Cheap (in-memory reads plus one /proc read) and best-effort: it must
        never fail or delay the reset itself.
        """
        try:
            cutoff = epoch() - 120
            failure_histogram: dict[str, int] = {}
            for f in self._poll_failure_log:
                if f.get("ts", 0) < cutoff:
                    continue
                key = f.get("errno_symbol") or f.get("reason", "unknown")
                failure_histogram[key] = failure_histogram.get(key, 0) + 1

            online = sum(1 for n in self.registered_nodes.values() if n.status == ConnectionStatus.ONLINE)
            forensics: dict[str, Any] = {
                "recvq_bytes": self._recvq_read_fn(),
                "poll_failures_120s": failure_histogram,
                "stuck_node_count": self._node_stuck_monitor.stuck_node_count(),
                "online_nodes": online,
                "registered_nodes": len(self.registered_nodes),
                "stall_age_s": int(duration_since_monotonic(self._last_any_node_success_monotonic)),
            }
            if self._tx_wedge_probe is not None:
                forensics["tx_wedge_active"] = bool(self._tx_wedge_probe())
        except Exception:  # noqa: BLE001
            log.warning("Reset forensics collection failed", exc_info=True)
            return {}
        return forensics

    def transport_snapshot(self) -> CoapTransportSnapshot:
        """The shared CoAP socket's state, for the diagnostics and the gateway status."""
        return CoapTransportSnapshot(
            context_reset_in_progress=self.context_reset_in_progress,
            context_reset_count=self.context_reset_count,
            last_context_reset=self.last_context_reset,
            last_reset_trigger=self._context_reset_trigger or None,
            context_resets=tuple(self._context_reset_log),
            poll_failures=tuple(self._poll_failure_log),
            stuck_nodes=tuple(
                StuckNode(device_id, duration, errno_val)
                for device_id, duration, errno_val in self._node_stuck_monitor.all_stuck_nodes()
            ),
            registered_node_count=len(self.registered_nodes),
        )

    def mesh_report(self, mesh_id: str, tx_wedged: bool | None) -> MeshReport:
        """Mesh ``mesh_id``'s health now (``MeshSweep.report``).

        Raises:
            KeyError: For a mesh the gateway does not run.
        """
        return self.sweeps[mesh_id].report(self.nodes_on(mesh_id), self._is_poll_suppressed, tx_wedged)

    def stall_cycles(self) -> dict[str, int]:
        """Each mesh's consecutive all-timeout cycles, by mesh id."""
        return {mesh_id: sweep.consecutive_all_timeout_cycles for mesh_id, sweep in self.sweeps.items()}

    async def _perform_context_reset(self, trigger: str) -> None:
        """Rebuild the CoAP context: the remedy for a dead socket reader.

        Destroys and recreates the aiocoap context inside the existing
        wrapper. Its callers are the two checks that look at the socket
        itself (``recvq_stall`` and ``recvq_growth``); each bounds its own
        fire rate, so there is no debounce here.
        """
        self._context_reset_trigger = trigger
        self.context_reset_in_progress = True

        reset_start = epoch()
        reset_start_monotonic = monotonic()

        try:
            stall_age = duration_since_monotonic(self._last_any_node_success_monotonic)

            # Forensics BEFORE the reset destroys the evidence (queue depth,
            # failure mix, wedge state). Rides in both durable surfaces below.
            forensics = self._collect_reset_forensics()
            stall_cycles = self.stall_cycles()

            # The structured event lives in ErrorStore (recorded below);
            # the log line is the operator-readable summary.
            log.info(
                f"🔄 CoAP context reset triggered "
                f"(trigger={trigger}, "
                f"stall_cycles={stall_cycles}, "
                f"last_success={stall_age:.0f}s ago)"
            )
            self._context_reset_log.append(
                {
                    "ts": reset_start,
                    "type": "started",
                    "trigger": trigger,
                    "reset_number": self.context_reset_count + 1,
                    "stall_cycles": stall_cycles,
                    "forensics": forensics,
                }
            )

            # Operator-observable record: a context reset is starting. Mirrors
            # the established mesh.codec ErrorStore pattern so reset events
            # surface via the errors / error_stats / error_rate diagnostic
            # endpoints instead of being trapped in an in-memory deque.
            error_store = get_error_store()
            if error_store is not None:
                error_store.record(
                    ErrorRecord(
                        timestamp=reset_start,
                        error_code="context_reset_started",
                        severity=Severity.MEDIUM,
                        component="mesh.transport",
                        message=(f"trigger={trigger} stall_cycles={stall_cycles} stall_age_s={int(stall_age)}"),
                        context=forensics,
                    )
                )

            # Replace the aiocoap context in-place. The CoAPRPC wrapper, its
            # Site, its registered RPC handlers, and its traffic_logger are
            # all wrapper-level state and survive the swap untouched. This
            # is critical because external holders — most notably
            # MeshService._rpc, set in start() and never refreshed — would
            # otherwise be left pointing at a wrapper whose context had
            # been shut down (manifests as LibraryShutdown on the next
            # send_command, surfaces in the UI as a generic 500).
            log.debug("Restarting CoAP context inside existing wrapper...")
            await self.rpc.restart_context()

            # Update context reset tracking. The stall health (last-success
            # timestamps, all-timeout cycles) is deliberately NOT touched: a
            # completed reset is not a node success. The first genuinely
            # successful poll cycle refreshes it (MeshSweep.end_cycle).
            self.context_reset_count += 1
            self.last_context_reset = epoch()

            log.info(f"✅ CoAP context reset complete (reset #{self.context_reset_count}, trigger={trigger})")
            self._context_reset_log.append(
                {
                    "ts": epoch(),
                    "type": "completed",
                    "trigger": trigger,
                    "duration_ms": int(duration_since_monotonic(reset_start_monotonic) * 1000),
                }
            )

            # Operator-observable record: reset completed cleanly. Severity
            # LOW because this is recovery, not failure — counted by
            # error_rate but not flagged as a problem.
            error_store = get_error_store()
            if error_store is not None:
                duration_ms = int((epoch() - reset_start) * 1000)
                error_store.record(
                    ErrorRecord(
                        timestamp=epoch(),
                        error_code="context_reset_completed",
                        severity=Severity.LOW,
                        component="mesh.transport",
                        message=f"trigger={trigger} duration_ms={duration_ms}",
                    )
                )

        except Exception as e:
            log.exception("❌ CONTEXT RESET FAILED")
            self._context_reset_log.append({"ts": epoch(), "type": "failed", "error": str(e)[:200]})

            # Operator-observable record: reset failed. HIGH severity because
            # the gateway is in a degraded state — the recovery mechanism
            # itself didn't recover.
            error_store = get_error_store()
            if error_store is not None:
                error_store.record_exception(
                    e,
                    component="mesh.transport",
                    error_code="context_reset_failed",
                    severity=Severity.HIGH,
                    context={
                        "trigger": trigger,
                        "stall_cycles": self.stall_cycles(),
                    },
                )
        finally:
            self.context_reset_in_progress = False
