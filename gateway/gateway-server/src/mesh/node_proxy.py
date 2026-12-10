# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Stateless transport-layer proxy for a mesh node.

A TransportNodeProxy holds the node's MAC and current URI, plus two composed
objects: NodeConnectivity (domain) and PropertySyncManager (transport).
Feature data accumulation belongs to the domain Node aggregate
(Node._feature_data / merge_feature_data), not the transport layer.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any, Optional

from src.core.devices.connectivity import DEFAULT_RPC_TIMEOUT_SEC, NodeConnectivity
from src.core.shared.clock import epoch, monotonic
from src.mesh.ansi_term import (
    ANSI_FG_GREEN,
    ANSI_FG_RED,
    ANSI_FG_YELLOW,
    ANSI_RESET,
)
from src.mesh.feature_data import ConnectionStatus
from src.mesh.mesh_sweep import DEFAULT_MESH_ID

if TYPE_CHECKING:
    from src.core.devices.use_cases.commands.commands_domain import PropertySyncState
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )
    from src.mesh.feature_encoder import PropAccess

log = logging.getLogger(__name__)


class TransportNodeProxy:
    """Transport-layer proxy for a mesh node."""

    # Mirrors NodeConfig.is_detached. Set by MeshService.set_node_detached
    # whenever toggle_detached fires. When True, poll_node skips the desired-
    # property push and the poll ingest skips Twin Wins / NV-default capture,
    # so the gateway stops enforcing configured values on this node.
    is_detached: bool

    # Full-read commission gate.
    # True until a successful fget clears it; poll_all_once reads this flag to
    # decide the CoAP verb for the next poll (fget vs get).
    needs_full_read: bool

    # Whether the most recent poll of this node was a full read (fget). Set at
    # the start of each poll. Separate from needs_full_read so the fget-failure
    # cooldown can send a get while needs_full_read remains True.
    last_poll_was_full_read: bool

    # fget-failure cooldown.
    # Consecutive fget failures since the last successful full read.
    fget_fail_count: int
    # Monotonic deadline: fget_on_cooldown() returns True while monotonic() < this value.
    # 0.0 means "not on cooldown".
    fget_cooldown_until_monotonic: float
    # One-log-per-episode latch: set True when the cooldown is first armed; reset only
    # on a successful full read so a persistently-unresponsive node logs exactly once.
    fget_unresponsive_logged: bool

    # ----- Diff-ack sync -----
    #
    # These three carry class-level defaults, unlike the annotation-only
    # attributes above. That is deliberate: `MagicMock(spec=TransportNodeProxy)`
    # builds its surface from the class, so an attribute that exists only as an
    # annotation is missing from every spec'd mock, and any production code that
    # *reads* one makes unrelated tests fail with AttributeError. The poll path
    # reads last_decoded_seq on every single poll, so the default is what keeps
    # that from becoming a standing tax on test fixtures. The values here are
    # immutable and match __init__.

    # The reportSeq (node key 29) carried by the last response from this node
    # that this gateway process fully ingested. Echoed back as the third poll
    # arg so the node can release the matching retention mask.
    #
    # None means "nothing decoded yet" and is sent as CBOR null. It is NOT 0 —
    # 0 is a live sequence value a freshly booted node really does report, so
    # defaulting to it would ack a report that was never received. In-memory
    # only: a gateway restart correctly re-enters the null state, because the
    # ingested-state guarantee it represents did not survive the restart.
    last_decoded_seq: int | None = None

    # False once this node returns a cleanly decoded response with no
    # reportSeq (firmware without the acknowledgement), True again if one
    # reappears. A timeout or garbled response leaves it unchanged: absence of
    # evidence is not evidence of such firmware. It feeds diagnostics. Poll args stay
    # 3-element for every node regardless of its value, because a node that
    # cannot parse a third arg cannot be detected without first sending one.
    ack_supported: bool = True

    # When last_decoded_seq last moved (epoch seconds), and how many polls have
    # gone by since. Together these are the triage signal for a node stuck
    # holding its retention mask: the node-side "mask has been non-empty for N
    # seconds" is not observable from here, and inventing it would be worse
    # than not having it, so this measures the gateway's own side of the loop.
    # A healthy node advances the ack every poll, so anything above 1 or 2 is
    # a node whose responses are not landing.
    last_ack_advanced_at: float | None = None
    polls_since_ack_advanced: int = 0

    # response_count when this node's last registration was acted on. Firmware
    # re-sends ``register`` on every advertisement until a request from the
    # gateway reaches it, so a node whose downlink is broken registers every few
    # seconds for as long as the break lasts; repeats with no answer in between
    # are one episode, not many. None until the first registration.
    registration_response_count: int | None = None

    # Every valid registration handled for this device, the repeats among them
    # (dropped because no answer came between them), and when the latest one
    # arrived (epoch seconds). A node whose downlink is broken shows here as a
    # climbing repeat count while its poll count stands still: the gateway
    # hears it, but nothing it sends gets back. The two log fields rate-limit
    # the line that says so.
    registrations_received: int = 0
    registrations_repeated: int = 0
    last_registration_at: float | None = None
    repeat_logged_monotonic: float | None = None
    repeats_since_logged: int = 0

    # ----- Ingest accounting -----
    #
    # A poll has two halves that fail independently: the node answered (the
    # radio worked) and the answer became state (ingestion worked). The
    # connectivity counters measure only the first, and they are reset the
    # instant the RPC returns — so a node whose every response is discarded
    # downstream can never reach the offline threshold. It reads *online*,
    # forever, with a twin frozen at whatever it last managed to ingest.
    # These four make the second half measurable.
    #
    # Note what `consecutive_ingest_failures == 0` does and does not promise:
    # it counts the answers the transport itself could not use (one it could
    # not decode, or a refusal). An answer the ingest port raised on is logged
    # and left unacknowledged, and shows
    # up here as last_ingested_at going stale while the counter sits at zero.
    # Read the two together.
    consecutive_ingest_failures: int = 0
    last_ingest_failure_at: float | None = None
    last_ingest_failure_reason: str | None = None
    last_ingested_at: float | None = None

    # When this gateway last received a response to a full read it asked for,
    # and why it asked. Deliberately limited to gateway-initiated reasons:
    # a full-SHAPED response can also arrive on a plain get (node boot, the
    # overflow redirect), but those causes live on the node and are not
    # inferable here — the gateway does no reboot detection of its own, and guessing
    # would put a confidently wrong field in front of whoever is triaging.
    last_full_read_at: float | None = None
    last_full_read_reason: str | None = None

    # Per-node poll serialization: one in-flight poll per node.
    # poll_all_once and the expedited loop can both target the same node
    # concurrently; aiocoap NSTART=1 would queue the second request anyway, but
    # with the second poll's rpc_timeout clock already running — its budget is
    # consumed waiting for the first exchange's slot, so it fails spuriously and
    # one slow event is double-counted by record_failed_poll. poll_node acquires
    # this lock around the RPC so each poll's timeout measures the node, not the
    # queue. See tests/integration/mesh/test_same_node_serialization.py.
    poll_lock: asyncio.Lock

    def __init__(
        self,
        node_mac: str,
        node_uri: str,
        sync_manager: Any,
        mesh_id: str = DEFAULT_MESH_ID,
        link_mac: str | None = None,
    ) -> None:
        """Construct a transport proxy. ``sync_manager`` is required — production
        wires it via MeshGateway._sync_manager_factory; tests must pass one explicitly.
        ``node_mac`` is the device id, which everything above the transport
        keys on; ``link_mac`` (default: the device id) is the radio's MAC on
        ``mesh_id``, the mesh the node is on (its radio's id), which polls it
        and to which its health is attributed (``src/mesh/device_links.py``)."""
        self.mac = node_mac
        self.uri = node_uri
        self.mesh_id = mesh_id
        self.link_mac = link_mac or node_mac
        self._connectivity = NodeConnectivity(mac=node_mac)
        self._sync_manager = sync_manager
        self.is_detached = False
        self.needs_full_read: bool = False
        self.last_poll_was_full_read: bool = False
        self.fget_fail_count: int = 0
        self.fget_cooldown_until_monotonic: float = 0.0
        self.fget_unresponsive_logged: bool = False
        self.last_decoded_seq: int | None = None
        self.ack_supported: bool = True
        self.last_ack_advanced_at: float | None = None
        self.polls_since_ack_advanced: int = 0
        self.consecutive_ingest_failures: int = 0
        self.last_ingest_failure_at: float | None = None
        self.last_ingest_failure_reason: str | None = None
        self.last_ingested_at: float | None = None
        self.last_full_read_at: float | None = None
        self.last_full_read_reason: str | None = None
        self.registrations_received: int = 0
        self.registrations_repeated: int = 0
        self.last_registration_at: float | None = None
        self.repeat_logged_monotonic: float | None = None
        self.repeats_since_logged: int = 0
        self.poll_lock = asyncio.Lock()

    # ----- Connectivity delegation -----

    @property
    def status(self) -> ConnectionStatus:
        return self._connectivity.status

    @status.setter
    def status(self, value: ConnectionStatus) -> None:
        self._connectivity.status = value

    @property
    def poll_count(self) -> int:
        return self._connectivity.poll_count

    @poll_count.setter
    def poll_count(self, value: int) -> None:
        self._connectivity.poll_count = value

    @property
    def response_count(self) -> int:
        return self._connectivity.response_count

    @response_count.setter
    def response_count(self, value: int) -> None:
        self._connectivity.response_count = value

    @property
    def failed_polls(self) -> int:
        return self._connectivity.failed_polls

    @failed_polls.setter
    def failed_polls(self, value: int) -> None:
        self._connectivity.failed_polls = value

    @property
    def last_response_time(self) -> Optional[float]:
        return self._connectivity.last_response_time

    @last_response_time.setter
    def last_response_time(self, value: Optional[float]) -> None:
        self._connectivity.last_response_time = value

    @property
    def last_response_monotonic(self) -> Optional[float]:
        return self._connectivity.last_response_monotonic

    @last_response_monotonic.setter
    def last_response_monotonic(self, value: Optional[float]) -> None:
        self._connectivity.last_response_monotonic = value

    @property
    def last_poll_attempt(self) -> float:
        return self._connectivity.last_poll_attempt

    @last_poll_attempt.setter
    def last_poll_attempt(self, value: float) -> None:
        self._connectivity.last_poll_attempt = value

    @property
    def last_poll_attempt_monotonic(self) -> float:
        return self._connectivity.last_poll_attempt_monotonic

    @last_poll_attempt_monotonic.setter
    def last_poll_attempt_monotonic(self, value: float) -> None:
        self._connectivity.last_poll_attempt_monotonic = value

    @property
    def initial_registration_time(self) -> float:
        return self._connectivity.initial_registration_time

    @initial_registration_time.setter
    def initial_registration_time(self, value: float) -> None:
        self._connectivity.initial_registration_time = value

    @property
    def online(self) -> bool:
        return self._connectivity.online

    @property
    def max_failed_polls(self) -> int:
        return self._connectivity.max_failed_polls

    @property
    def next_poll_at(self) -> float | None:
        return self._connectivity.next_poll_at

    @property
    def effective_poll_interval_sec(self) -> float:
        return self._connectivity.effective_poll_interval_sec

    @property
    def attempt_in_flight(self) -> bool:
        return self._connectivity.attempt_in_flight

    @property
    def attempt_deadline_at(self) -> float | None:
        return self._connectivity.attempt_deadline_at

    def apply_poll_schedule(
        self,
        *,
        max_failed_polls: int,
        poll_interval_sec: float,
        offline_retry_interval_sec: float,
        rpc_timeout_sec: float = DEFAULT_RPC_TIMEOUT_SEC,
    ) -> None:
        self._connectivity.apply_poll_schedule(
            max_failed_polls=max_failed_polls,
            poll_interval_sec=poll_interval_sec,
            offline_retry_interval_sec=offline_retry_interval_sec,
            rpc_timeout_sec=rpc_timeout_sec,
        )

    def stamp_cycle_period(self, period_sec: float | None) -> None:
        self._connectivity.stamp_cycle_period(period_sec)

    def record_poll_attempt(self, *, from_sweep: bool = False) -> None:
        self._connectivity.record_poll_attempt(from_sweep=from_sweep)

    def record_successful_response(self) -> bool:
        return self._connectivity.record_successful_response()

    def record_failed_poll(self, max_failed_polls: int = 3) -> bool:
        return self._connectivity.record_failed_poll(max_failed_polls=max_failed_polls)

    def mark_online(self) -> bool:
        return self._connectivity.mark_online()

    def should_retry_offline(self, offline_timeout: int = 30) -> bool:
        return self._connectivity.should_retry_offline(offline_timeout=offline_timeout)

    def mark_retry_due(self) -> None:
        self._connectivity.mark_retry_due()

    @property
    def retry_due(self) -> bool:
        return self._connectivity.retry_due

    def fget_on_cooldown(self) -> bool:
        """Return True while the fget cooldown window is active.

        The window is armed when ``fget_fail_count`` reaches the configured
        maximum.  Uses the monotonic clock (immune to NTP wall-clock steps)
        exactly like ``NodeConnectivity.should_retry_offline``.
        """
        return monotonic() < self.fget_cooldown_until_monotonic

    # ----- Transport identity -----

    def update_uri(self, new_uri: str) -> None:
        log.debug("Node %s URI updated from %s to %s", self.mac, self.uri, new_uri)
        self.uri = new_uri

    def get_state(self) -> dict[str, Any]:
        return {
            "mac": self.mac,
            "uri": self.uri,
        }

    # ----- Property sync delegation -----

    def set_desired_property(
        self,
        feature_set: str,
        property_name: str,
        value: Any,
        *,
        source_kind: SourceKind | None = None,
        source_subsystem: SourceSubsystem | None = None,
        source_actor: str | None = None,
        client_ip: str | None = None,
        auth_source: str | None = None,
        request_id: str | None = None,
        undo_value: Any = None,
        access: PropAccess | None = None,
    ) -> PropertySyncState:
        """Forward a desired-property write to the underlying PSM.

        ``access`` is given for a set the registry does not compile (one
        learned from the node's bundle).

        The four ``source_*`` / ``request_id`` keyword arguments carry the
        audit attribution to :py:meth:`PropertySyncManager.set_desired_property`,
        which caches them on :py:class:`PropertySyncState` for downstream
        DeviceEvent emission at every later transition (Twin Wins re-queue,
        retries, etc.). All four default to ``None`` so existing call sites
        that pass only positional arguments continue to work unchanged.
        """
        return self._sync_manager.set_desired_property(
            feature_set,
            property_name,
            value,
            source_kind=source_kind,
            source_subsystem=source_subsystem,
            source_actor=source_actor,
            client_ip=client_ip,
            auth_source=auth_source,
            request_id=request_id,
            undo_value=undo_value,
            access=access,
        )

    def get_property_sync_state(self, feature_set: str, property_name: str) -> Optional[PropertySyncState]:
        return self._sync_manager.get_property_sync_state(feature_set, property_name)

    def get_all_property_sync_states(self) -> dict[str, dict[str, PropertySyncState]]:
        return self._sync_manager.get_all_property_sync_states()

    def apply_reported_state(
        self,
        full_state: dict[str, Any],
        nv_registry: dict[str, set[Any]],
    ) -> None:
        """Apply a fresh reported-state poll result to the sync state machine.

        Forwards to ``_sync_manager.process_reported_values`` (Twin Wins drift
        detection) and ``_sync_manager.capture_nv_defaults`` (re-arm SYNCED
        entries for newly-observed RW_NV properties). Both are no-ops when
        ``is_detached=True`` — detached mode means the gateway must
        not enforce desired configuration on this node, and re-arming Twin
        Wins on every poll is exactly that enforcement.
        """
        if self.is_detached:
            return
        self._sync_manager.process_reported_values(full_state)
        self._sync_manager.capture_nv_defaults(full_state, nv_registry)

    # ----- __str__ -----

    def __str__(self) -> str:
        status_color = {
            ConnectionStatus.ONLINE: ANSI_FG_GREEN,
            ConnectionStatus.OFFLINE: ANSI_FG_RED,
            ConnectionStatus.UNKNOWN: ANSI_FG_YELLOW,
        }.get(self.status, ANSI_RESET)

        status_str = f"{status_color}{self.status.value}{ANSI_RESET}"
        poll_stats = f"polls={self.response_count}/{self.poll_count}"
        if self.last_response_time:
            time_since = epoch() - self.last_response_time
            last_resp_str = f"last_resp={time_since:.1f}s ago"
        else:
            last_resp_str = "last_resp=never"

        parts = [
            f"mac={self.mac}",
            f"status={status_str}",
            poll_stats,
            last_resp_str,
            f"failed={self.failed_polls}",
        ]

        return f"TransportNodeProxy({', '.join(parts)})"
