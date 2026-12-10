# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Ports for the devices bounded context.

These Protocols define what core needs from driven adapters (persistence,
registries) and from the mesh boundary. Adapters in src/infrastructure/ and
src/core/ implement these ports; core code depends only on the
Protocols, never on the concrete implementations.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any, Protocol, TypeAlias, TypeVar, runtime_checkable

from src.mesh.feature_data import ConnectionStatus

if TYPE_CHECKING:
    from src.core.devices.device_note import DeviceNote
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )
    from src.mesh.feature_encoder import FeatureSet

T = TypeVar("T")


# ============================================================
# Mesh boundary ports
# ============================================================


@runtime_checkable
class ForceReadPort(Protocol):
    """One-shot, deadband-bypassing read requests keyed by device MAC.

    Structurally satisfied by ``OnDemandReadQueue``. PropertySyncManager uses
    it to request fresh evidence for the Twin Wins verify window: firmware
    reports differentially and folds acknowledged values into its diff
    snapshot, so after a write the gateway's accumulated twin may hold a stale
    pre-write value indefinitely. Enqueueing the written property guarantees
    it appears in the next poll response regardless of deadband state.
    """

    def enqueue(self, mac: str, targets: Mapping[str, list[str]]) -> None:
        """Queue one-shot reads of ``{feature_name: [prop_name, ...]}`` for ``mac``.

        Coalescing and idempotent; unknown names are skipped with a warning.
        """
        ...


# ============================================================
# In-memory registry ports (driven adapters)
# ============================================================


@runtime_checkable
class NodeRegistryPort(Protocol):
    """In-memory index of live device Node objects.

    The subset of NodeRegistry methods core use-cases and the mesh ingestion
    path use. The concrete NodeRegistry in src/core/devices/node_domain.py
    satisfies this port structurally.
    """

    def get(self, device_id: str) -> Any:
        """Return the Node for device_id, or None if not registered."""
        ...

    def get_or_create(self, device_id: str) -> Any:
        """Return an existing Node or create and register a new one."""
        ...

    def all(self) -> list:
        """Return all registered Node objects."""
        ...

    def node_for_mac(self, mac: str) -> Any:
        """Return the node_id for a device MAC, or None if unknown."""
        ...

    def get_feature_data_snapshot(self, device_id: str) -> dict:
        """Return a copy of the node's current feature_data, or {} if unknown."""
        ...


# ============================================================
# Domain ports (merged from src/core/devices/ports.py)
# ============================================================


# Notified on ONLINE <-> OFFLINE transitions. Receives the node MAC,
# previous status, and new status. Observers run synchronously inside
# the asyncio event loop — they must not block. Observers must tolerate
# being called with transitions they don't care about.
NodeStatusChangeObserver: TypeAlias = Callable[[str, ConnectionStatus, ConnectionStatus], None]


# Notified when an already-registered node re-registers. Receives the
# node MAC. Fired by MeshGateway.handle_registration for the first
# registration since the node last answered a poll, not for the repeats a
# node sends on every advertisement until it is reached. The devices
# context wires an observer here that marks the node's feature accumulator
# for reclassification on the next poll and fans out the rejoin.
RegistrationObserver: TypeAlias = Callable[[str], None]


class StorePort(Protocol):
    """Port for the generic in-memory record store.

    The concrete implementation is ``src.infrastructure.store.store.Store``,
    which satisfies this protocol via duck typing.
    """

    def is_registered(self, record_type: type[T]) -> bool: ...
    def get(self, record_type: type[T], key: str) -> T | None: ...
    def get_all(self, record_type: type[T]) -> list[T]: ...
    def put(
        self,
        record_type: type[T],
        key: str,
        record: T,
        *,
        source: str | None = None,
    ) -> None: ...
    def delete(
        self,
        record_type: type[T],
        key: str,
        *,
        source: str | None = None,
    ) -> None: ...
    def query(self, record_type: type[T], predicate: Callable[[T], bool]) -> list[T]: ...
    def register_observer(
        self,
        record_type: type[T],
        observer: Callable[[str, T | None, str | None], None],
    ) -> None: ...


class TransportNodeView(Protocol):
    """Read-only transport view of a mesh node.

    Exposes connectivity state and property-sync helpers only. Aggregate
    reads (get_feature_set / get_feature_data) are intentionally NOT part
    of this Protocol — those live on the domain Node aggregate, accessed
    via NodeRegistry, not through the transport proxy.
    """

    # -- Identity --
    @property
    def mac(self) -> str: ...

    @property
    def uri(self) -> str: ...

    # -- Connectivity state --
    @property
    def status(self) -> ConnectionStatus: ...

    @property
    def online(self) -> bool: ...

    @property
    def poll_count(self) -> int: ...

    @property
    def response_count(self) -> int: ...

    @property
    def failed_polls(self) -> int: ...

    @property
    def last_response_time(self) -> float | None: ...

    @property
    def last_poll_attempt(self) -> float: ...

    @property
    def initial_registration_time(self) -> float: ...

    # -- Connectivity mutation --
    def record_poll_attempt(self, *, from_sweep: bool = False) -> None: ...

    def record_successful_response(self) -> bool: ...

    def record_failed_poll(self, max_failed_polls: int = 3) -> bool: ...

    def mark_online(self) -> bool: ...

    def should_retry_offline(self, offline_timeout: int = 30) -> bool: ...

    def update_uri(self, new_uri: str) -> None: ...

    def get_state(self) -> dict[str, Any]: ...

    # -- Property sync --
    def set_desired_property(self, feature_set: str, property_name: str, value: Any) -> Any: ...

    def get_property_sync_state(self, feature_set: str, property_name: str) -> Any | None: ...

    def get_all_property_sync_states(self) -> dict[str, dict[str, Any]]: ...


class PollIngestPort(Protocol):
    """Where the mesh transport hands every poll: the devices context's one ingest path.

    Concrete: ``src.core.devices.use_cases.poll_ingest.PollIngest``. The
    transport calls ``ingest`` once per poll, answered or not, and
    acknowledges a node's report only when the call returns; one that
    raises leaves the report for the node to send again. The mesh's update
    observers are told after it, and only told.
    """

    def ingest(
        self,
        twin: Any,
        update_data: dict[str, Any],
        *,
        full: bool,
        forced_targets: dict[str, list[str]] | None = None,
        forced_latency_ms: float | None = None,
    ) -> None:
        """Ingest one poll of ``twin``; raises when it did not land."""
        ...


class ExpectedDownPort(Protocol):
    """The rules for when a node is expected to go silent, which the mesh transport consults.

    Concrete: ``src.core.devices.use_cases.services.expected_down_windows.ExpectedDownWindows``.
    The transport hands over what each poll delivered and reported, asks
    about each poll failure and counts nothing for one this expects, and
    has it forget a node that registers or is released. Each call is
    best-effort to the transport: one that raises never fails the poll.
    """

    def on_writes_delivered(self, twin: Any, sent: Mapping[str, Mapping[str, Any]]) -> None:
        """A poll delivered ``sent`` (feature set → property → value) to ``twin``'s node."""
        ...

    def on_report(self, device_id: str, report: Mapping[str, Any]) -> None:
        """A poll of the node brought ``report``."""
        ...

    def failure_is_expected(self, device_id: str, reason: str) -> bool:
        """Whether a poll failure of the node is part of a reboot it is expected to make."""
        ...

    def forget(self, device_id: str) -> None:
        """Drop what is held for the node."""
        ...


class MeshServicePort(Protocol):
    """Port for the mesh transport layer.

    The concrete implementation is
    ``src.mesh.service.MeshService``,
    which satisfies this protocol via duck typing.
    """

    def set_desired_property(
        self,
        device_id: str,
        feature_set: str,
        prop: str,
        value: Any,
        *,
        source: str | None = None,
        source_kind: SourceKind | None = None,
        source_subsystem: SourceSubsystem | None = None,
        source_actor: str | None = None,
        client_ip: str | None = None,
        auth_source: str | None = None,
        request_id: str | None = None,
        undo_value: Any = None,
    ) -> dict[str, Any]: ...
    def enqueue_force_read(self, mac: str, targets: Mapping[str, list[str]]) -> bool: ...
    def request_expedited_poll(self, device_id: str) -> None: ...
    def get_node(self, device_id: str) -> TransportNodeView | None: ...
    def node_learned_sets(self, device_id: str) -> Mapping[str, FeatureSet]:
        """The sets learned from the bundle a node runs, by name; empty if it runs none."""
        ...

    def node_learned_hints(self, device_id: str) -> Mapping[str, Mapping[str, Any]]:
        """The spec hints of each of ``node_learned_sets``, by set name."""
        ...

    def get_reported_property(self, device_id: str, feature_set: str, prop: str) -> Any:
        """The value the device last reported for one property, or None."""
        ...

    def get_discovered_nodes(self) -> list[Any]: ...
    def mesh_reports(self) -> list[Any]:
        """Each running mesh's health (``src.mesh.mesh_sweep.MeshReport``), in radio order."""
        ...

    async def send_command(self, device_id: str, command: str) -> str:
        """Run a firmware CLI command on the device and return its text reply.

        Raises:
            MeshNodeNotFoundError: Device not found on mesh network.
            MeshNodeOfflineError: Device is offline.
            MeshServiceUnavailableError: RPC service not initialized.
            MeshCommandTimeoutError: The node did not answer within its CoAP budget.
        """
        ...

    async def send_command_in_poll_slot(self, device_id: str, command: str) -> str:
        """``send_command`` after the node's poll in flight, inside a poll slot.

        For jobs that send to many nodes: the deadline measures the node, not
        a queue behind its poll. Raises as ``send_command`` does.
        """
        ...

    def reset_node_stats(self, device_id: str) -> bool: ...
    def clear_sync_states(self, device_id: str) -> None: ...
    def seed_sync_states(self, device_id: str, states: dict[str, dict[str, Any]]) -> None: ...
    def set_node_detached(self, device_id: str, *, is_detached: bool) -> None: ...
    def set_needs_full_read(self, mac: str) -> None:
        """Arm the transport proxy for *mac* to force a full fget on its next poll.

        No-op when the MAC is unknown (proxy may already be gone).
        """
        ...

    def release_node(self, mac: str) -> None:
        """The device record for *mac* was deleted: stop polling it unless it is answering.

        An answering node is armed for a full read and re-commissions from its
        next poll; a silent one is forgotten. No-op when the MAC is unknown.
        """
        ...

    async def poll_node_and_wait(
        self,
        device_id: str,
        *,
        full_get: bool = False,
        targets: Mapping[str, list[str]] | None = None,
    ) -> bool:
        """Poll a device now and wait for the CoAP round-trip to complete.

        Updates the twin in place, so the caller can read fresh values
        afterwards. With ``full_get`` the device returns every property rather
        than only what changed, which is what makes a reading and the vector it
        was computed from coherent. With ``targets``
        (``{feature_name: [property_name, ...]}``) the poll is a plain ``get``
        that carries those properties regardless of deadband — the same
        coherence for the properties named, at a fraction of the payload a
        full read pushes through a deep row. The two are exclusive.

        Returns:
            True if the device responded; False on timeout or transport error.
            Callers that classify on the values afterwards **must** check it —
            a False here means the twin still holds whatever it held before.

        Raises:
            MeshServiceUnavailableError: Mesh gateway not initialized.
            MeshNodeNotFoundError: Device not found on mesh network.
        """
        ...

    def register_update_callback(
        self,
        callback: Callable[..., None],
    ) -> None: ...
    def register_write_observer(
        self,
        callback: Callable[[str, str, str, Any], None],
    ) -> None: ...


class AuditLogRepoPort(Protocol):
    """Port for audit log writes.

    Concrete: ``src.infrastructure.persistence.repositories.audit_log.AuditLogRepository``.
    """

    def write(
        self,
        *,
        action: str,
        target: str,
        user: str,
        details: dict[str, Any],
    ) -> None: ...


class DeviceNoteRepoPort(Protocol):
    """Port for per-device operator notes.

    Concrete: ``src.infrastructure.persistence.repositories.device_notes.DeviceNoteRepository``.

    ``get`` exists separately from ``list_for_node`` because the delete is a
    hard delete: the audit row written by the caller is the only surviving
    record of a removed note, so the caller has to be able to read one by id
    before it stops existing.
    """

    def list_for_node(self, node_id: str, *, limit: int = ...) -> list[DeviceNote]: ...

    def add(self, node_id: str, *, body: str, author: str | None) -> DeviceNote: ...

    def get(self, note_id: int) -> DeviceNote | None: ...

    def delete(self, note_id: int) -> bool: ...


class CalibrationRepoPort(Protocol):
    """Port for the calibration readings a pack's commissioning wizard sends.

    The readings are the fields the pack's model adds to the commissioning
    request (the ``commission_node`` request model slot), by field name;
    what they mean is the pack's. A pack provides the writer under
    ``CorePort.CALIBRATION_REPO``; with none, the core records no reading.
    """

    def audit_details(self, readings: Mapping[str, Any]) -> Mapping[str, Any]:
        """What the commissioning audit row records of the readings, by key."""
        ...

    def write_readings(self, node_id: str, *, commissioned_by: str, readings: Mapping[str, Any]) -> None:
        """Keep the readings, once the device is commissioned."""
        ...


class BroadcastStateRepoPort(Protocol):
    """Persist + read the last fleet broadcast (word + source).

    Satisfied by the settings repository of the pack that sets the word, via
    duck typing. The handler writes the row on every transition; the getter is defensive and
    never raises, so the startup seed read can degrade to "no record".
    """

    def set_last_broadcast(
        self,
        *,
        word: int,
        source_kind: str,
        source_subsystem: str | None,
        source_actor: str | None,
    ) -> Any: ...

    def get_last_broadcast(self) -> dict[str, Any] | None: ...


class RejoinObserver(Protocol):
    """Observer for node re-registration (rejoin) events.

    Fired when a previously-confirmed node sends a UDP register
    on port 2113 — typically after a reboot, Wi-SUN rejoin cycle,
    or OTA install. First-time registrations (new nodes joining)
    do NOT fire this event.

    Named ``RejoinObserver`` to avoid collision with the existing
    synchronous ``RegistrationObserver`` TypeAlias (used by the mesh
    low-level registration callback for feature-set reclassification).
    """

    async def on_rejoin(self, device_id: str) -> None:
        """Called when a confirmed node re-registers.

        Args:
            device_id: The node's MAC address in canonical form
                     (e.g., "AA:BB:CC:DD:EE:FF:GG:HH").
        """
        ...
