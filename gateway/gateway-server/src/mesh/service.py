# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Mesh service orchestration layer.

Provides high-level interface for mesh network operations including
node discovery, data polling, and callback management. Coordinates
CoAP and UDP6 communication layers with observability features.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import nullcontext
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping, Sequence
    from contextlib import AbstractAsyncContextManager

    from src.core.devices.ports import (
        ExpectedDownPort,
        NodeStatusChangeObserver,
        PollIngestPort,
        RegistrationObserver,
    )
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )
    from src.mesh.border_router.contract import RoutedNode, TopologyMode
    from src.mesh.border_router.radios import Mesh
    from src.mesh.broadcast_status import BroadcastStatusProvider
    from src.mesh.coap_rpc import MeshTiming
    from src.mesh.device_links import LinkStore, MeshLink
    from src.mesh.feature_encoder import FeatureSet
    from src.mesh.node_proxy import TransportNodeProxy
    from src.mesh.transport_health import CoapTransportSnapshot, Udp6ListenerSnapshot

import aiocoap.error

from src.core.shared.clock import monotonic, sleep
from src.infrastructure.config import get_settings
from src.infrastructure.tasks.supervised_task import create_supervised_task
from src.mesh import CoAPTrafficLogger, PerformanceMonitor
from src.mesh.device_links import DeviceLinks
from src.mesh.features_desc import get_registry
from src.mesh.gateway import MeshGateway
from src.mesh.interface_prefixes import mesh_by_prefix, source_in_meshes
from src.mesh.mesh_sweep import MeshReport, MeshRoute
from src.mesh.transport_factory import coap_transport, udp6_transport
from src.mesh.tx_wedge_detector import TxWedgeDetector

log = logging.getLogger(__name__)

# Safety bound on `cmore` follow-ups when reassembling a chunked CLI response.
# The firmware caps a response at CLI_MAX_RESPONSE_LEN (2048 B); this is a
# generous ceiling so a misbehaving node can never spin the loop. Intentionally
# decoupled from the firmware's exact chunk size — the gateway just follows the
# `more` flag and stops here as a backstop.
_CLI_RPC_TIMEOUT_SEC = 5.0
_CLI_MAX_RESPONSE_CHUNKS = 64

# A command that answers later (`ot`, a Python command: the node asks its
# coprocessor or its VM) replies with an empty chunk that has `more` set, and
# the same to each `cmore` until it has the answer. Paging never sends one: a
# chunk with text to come is never empty. The gateway asks again at this pace,
# for at most this long: the node core's longest is `ot` at 12 s.
_CLI_PENDING_POLL_SEC = 0.25
_CLI_PENDING_MAX_SEC = 15.0

# What the poll cadence is when the mesh is not up yet, or the running config
# does not carry one. Matches MeshGateway's own documented default so a caller
# reading the interval before startup gets the value startup will install.
_DEFAULT_POLL_INTERVAL_SEC = 5.0

# How often the registry is topped up from each border router's routing graph. A node that
# appears between passes waits at most this long plus one offline retry to be
# polled; the D-Bus read is one property, so this is cheap.
ROUTED_NODE_SEED_INTERVAL_SEC = 60.0


def _parse_cli_chunk(envelope: Any) -> Optional[tuple[int, bool, str]]:
    """Validate a chunked-CLI response envelope ``[seq, more, text]``.

    Returns ``(seq, more, text)`` or ``None`` if the shape is unexpected.
    """
    if not isinstance(envelope, list | tuple) or len(envelope) != 3:
        return None
    seq, more, text = envelope
    if not isinstance(seq, int) or not isinstance(more, bool) or not isinstance(text, str):
        return None
    return seq, more, text


async def _drain_cli_chunks(
    first: tuple[int, bool, str],
    pull: Callable[[int], Awaitable[Any]],
    command: str,
) -> tuple[list[str], bool]:
    """Pull a chunked CLI response to its end: the texts, and whether more was left.

    An empty chunk with ``more`` set is not a chunk: the node has not answered
    yet, so the gateway asks again every ``_CLI_PENDING_POLL_SEC``, for up to
    ``_CLI_PENDING_MAX_SEC``, without counting it against the chunk cap.
    """
    from src.core.devices.exceptions import MeshCommandTimeoutError

    seq, more, text = first
    parts: list[str] = []
    pending_since: float | None = None
    while True:
        if more and text == "":
            if pending_since is None:
                pending_since = monotonic()
            elif monotonic() - pending_since >= _CLI_PENDING_MAX_SEC:
                raise MeshCommandTimeoutError(command, timeout_seconds=_CLI_PENDING_MAX_SEC)
            await sleep(_CLI_PENDING_POLL_SEC)
        else:
            parts.append(text)
            if not more or len(parts) >= _CLI_MAX_RESPONSE_CHUNKS:
                return parts, more
        nxt = _parse_cli_chunk(await pull(seq))
        if nxt is None:
            return parts, more
        seq, more, text = nxt


class MeshService:
    """Orchestrate mesh network discovery and data polling.

    Manages lifecycle of CoAP and UDP6 RPC services, coordinates
    periodic node discovery via multicast, and provides callbacks
    for node data updates. Supports optional observability logging
    for traffic analysis and performance metrics.
    """

    def __init__(
        self,
        rpc: Any = None,
        udp_rpc: Any = None,
        multicast_address: Optional[str] = None,
        meshes: Sequence[Mesh] = (),
        on_demand_read_queue: Any = None,
        broadcast_status_provider: BroadcastStatusProvider | None = None,
        link_store: LinkStore | None = None,
    ) -> None:
        """Initialize MeshService.

        Args:
            rpc: Optional CoAP RPC instance (for testing)
            udp_rpc: Optional UDP6 RPC instance (for testing)
            multicast_address: Optional multicast address for discovery
            meshes: The meshes the gateway runs, each a radio and its border
                router. Empty: one mesh with no border router behind it (a
                test's in-memory transport).
            on_demand_read_queue: Optional force-report queue. Duck-typed
                as ``Any`` so this module doesn't import from the application
                layer (the import-linter contract forbids that — only lifespan
                may bridge); lifespan injects the concrete OnDemandReadQueue.
            broadcast_status_provider: Where every advertisement reads its
                status word (``src/mesh/broadcast_status.py``). None: the
                gateway's default, which always sends 0.
            link_store: Where each device's links persist
                (``src/mesh/device_links.py``). None: in memory only.
        """
        self._rpc = rpc
        self._udp_rpc = udp_rpc
        self._multicast_address = multicast_address
        self._meshes: tuple[Mesh, ...] = tuple(meshes)
        self._gateway: Optional[MeshGateway] = None
        self._background_tasks: list[asyncio.Task[None]] = []
        self._write_observers: list[Callable[..., Any]] = []
        self._observer_failure_counts: dict[str, int] = {}
        # Observers registered before start() are buffered here and drained
        # into the gateway once it is constructed. Mirrors the pending-list
        # semantics used by other pre-start registration points.
        self._pending_status_change_observers: list[NodeStatusChangeObserver] = []
        self._pending_registration_observers: list[RegistrationObserver] = []
        self._pending_node_registry: Any = None
        # Where every poll is ingested, handed to the gateway when it starts.
        self._poll_ingest: PollIngestPort | None = None
        # The rules for when a node is expected to go silent, handed to the
        # gateway when it starts.
        self._expected_down: ExpectedDownPort | None = None
        # The domain NodeRegistry, kept here as well as forwarded to the
        # gateway, so a write path can read what a device last reported.
        self._node_registry: Any = None
        self.traffic_logger: CoAPTrafficLogger | None = None
        self.performance_monitor: PerformanceMonitor | None = None
        self._sync_manager_factory: Any = None
        # Force-report queue for calibration / diagnostic one-shot reads.
        # Optional — production composition injects one via lifespan; in-test
        # MeshService instances may omit it and force-report support is no-op.
        self.on_demand_read_queue: Any = on_demand_read_queue
        # Burst-classifier NodeStuckMonitor (injected by the lifespan before start()).
        # None → MeshGateway creates its own with default thresholds.
        self._node_stuck_monitor: Any = None
        # Where the constructed MeshGateway reads the word every advertisement
        # carries. Forwarded into MeshGateway during start().
        self._broadcast_status_provider = broadcast_status_provider
        self._link_store = link_store
        # RCP TX-wedge detectors, one per mesh whose adapter reads a transmit
        # counter (built in start(); each samples its radio's transmit time and
        # alerts on an RF-side transmit wedge).
        self._tx_wedge_detectors: dict[str, TxWedgeDetector] = {}

    # ── Composition-root ports ───────────────────────────────────────
    # Typed public accessors the composition root wires against, instead of
    # reaching into MeshService privates. The pre-start injectors
    # (``sync_manager_factory``, ``node_stuck_monitor``) must be set before
    # ``start()`` — the gateway threads their values in at construction; setting
    # them afterwards has no effect on the running gateway.

    @property
    def gateway(self) -> Optional[MeshGateway]:
        """The live :class:`MeshGateway`, or ``None`` before ``start()`` / after ``stop()``.

        The composition root wires downstream services (the packs' services, the
        command service, mock topology) against this handle without touching the private attribute.
        """
        return self._gateway

    @property
    def node_stuck_monitor(self) -> Any:
        """The burst-classifier ``NodeStuckMonitor``.

        Set before ``start()`` so the constructed gateway receives it; read by
        the composition root when subscribing the stuck-clearance observer.
        """
        return self._node_stuck_monitor

    @node_stuck_monitor.setter
    def node_stuck_monitor(self, monitor: Any) -> None:
        self._node_stuck_monitor = monitor

    @property
    def sync_manager_factory(self) -> Any:
        """Factory the gateway uses to build a per-node property-sync manager.

        Injected by the composition root before ``start()`` (the gateway captures
        it at construction).
        """
        return self._sync_manager_factory

    @sync_manager_factory.setter
    def sync_manager_factory(self, factory: Any) -> None:
        self._sync_manager_factory = factory

    async def start(self) -> None:
        """Start mesh service and begin background tasks.

        Initializes CoAP and UDP6 RPC servers, configures optional
        observability logging, and starts periodic node discovery
        and polling tasks.

        Raises:
            Exception: If RPC initialization fails. Logs error and
                sets gateway to None.
        """
        try:
            log.info("Starting mesh service...")

            # Initialize in-memory observability buffers (always on)
            traffic_logger = CoAPTrafficLogger()
            performance_monitor = PerformanceMonitor()
            self.traffic_logger = traffic_logger
            self.performance_monitor = performance_monitor

            # Use injected instances or create defaults.
            # Bind to all interfaces (::) so mesh nodes can reach us.
            settings = get_settings()
            if not self._rpc:
                self._rpc = await coap_transport().create_server(bind=("::", settings.MESH_COAP_PORT))

            # Attach traffic logger to CoAP RPC
            self._rpc.traffic_logger = traffic_logger

            if not self._udp_rpc:
                self._udp_rpc = await udp6_transport().create_server(bind=("::", settings.MESH_UDP_PORT))

            from src.mesh.time_jump_detector import TimeJumpDetector

            time_jump_detector = TimeJumpDetector(threshold_ms=100)
            self._gateway = MeshGateway(
                self._rpc,
                self._udp_rpc,
                self._multicast_address,
                traffic_logger=traffic_logger,
                performance_monitor=performance_monitor,
                sync_manager_factory=self._sync_manager_factory,
                on_demand_read_queue=self.on_demand_read_queue,
                time_jump_detector=time_jump_detector,
                node_stuck_monitor=self._node_stuck_monitor,
                broadcast_status_provider=self._broadcast_status_provider,
                meshes=self._routes() or None,
                mesh_of=self._mesh_of,
                links=DeviceLinks(self._link_store),
                accepts_source=self._source_filter(),
                strict_ids=bool(self._meshes) and all(m.adapter.capabilities.ids_are_eui64 for m in self._meshes),
            )

            # Drain any observers registered before the gateway was constructed.
            for observer in self._pending_status_change_observers:
                self._gateway.register_status_change_observer(observer)
            self._pending_status_change_observers.clear()

            for reg_observer in self._pending_registration_observers:
                self._gateway.register_registration_observer(reg_observer)
            self._pending_registration_observers.clear()

            # Drain any node_registry that was set before the gateway was constructed.
            if self._pending_node_registry is not None:
                self._gateway.set_node_registry(self._pending_node_registry)
                self._pending_node_registry = None
            if self._poll_ingest is not None:
                self._gateway.set_poll_ingest(self._poll_ingest)
            if self._expected_down is not None:
                self._gateway.set_expected_down(self._expected_down)

            if settings.MESH_AUTO_START_LOOPS:
                for name, loop in self._gateway.background_loops():
                    self._background_tasks.append(create_supervised_task(loop, component="mesh", name=name))
                for mesh in self._meshes:
                    self._start_mesh_tasks(mesh, seed=settings.MESH_SEED_FROM_ROUTING_GRAPH)
            else:
                log.info("MESH_AUTO_START_LOOPS=false — skipping background poll/advertise tasks")
            log.info("Mesh service started successfully")
        except Exception:
            log.exception("Failed to start mesh service")
            self._gateway = None

    def _routes(self) -> list[MeshRoute]:
        return [
            MeshRoute(
                id=mesh.id,
                technology=mesh.technology,
                timing=mesh.adapter.capabilities.timing,
                interface=mesh.adapter.interface,
                advertise_source=mesh.adapter.advertise_source,
            )
            for mesh in self._meshes
        ]

    def _source_filter(self) -> Optional[Callable[[tuple[Any, ...]], bool]]:
        """Which sources may register: one a mesh interface's prefix holds (``interface_prefixes``).

        ``None``, every source, when a mesh has no interface: an in-memory
        mesh, which nothing off the host reaches.
        """
        interfaces = [mesh.adapter.interface for mesh in self._meshes if mesh.adapter.interface]
        if not self._meshes or len(interfaces) < len(self._meshes):
            return None
        return lambda source: source_in_meshes(source, interfaces)

    def _mesh_of(self, address: str) -> Optional[str]:
        """The mesh a node registering from ``address`` is on (see ``interface_prefixes``)."""
        if len(self._meshes) <= 1:
            return self._meshes[0].id if self._meshes else None
        interfaces = {mesh.id: mesh.adapter.interface for mesh in self._meshes if mesh.adapter.interface}
        return mesh_by_prefix(address, interfaces)

    def _start_mesh_tasks(self, mesh: Mesh, *, seed: bool) -> None:
        """Start one mesh's border-router tasks, each where its adapter offers what the task reads.

        The routed-node seed runs where the adapter lists routed nodes, and the
        TX-wedge detector where it reads a transmit counter. A mesh with no
        detector reports ``tx_wedged`` as ``None``: nothing watches it.
        """
        gateway = self._gateway
        assert gateway is not None
        adapter = mesh.adapter
        if seed and adapter.routed_nodes is not None:
            self._background_tasks.append(
                create_supervised_task(
                    self._seed_routed_nodes_periodically(gateway, adapter.routed_nodes, mesh.id),
                    component="mesh",
                    name=f"mesh-routed-node-seed-{mesh.id}",
                )
            )
        if adapter.tx_counter is None:
            return
        sweep = gateway.sweeps[mesh.id]
        detector = TxWedgeDetector(
            read_tx_duration=adapter.tx_counter,
            fleet_stalled=lambda: sweep.consecutive_all_timeout_cycles >= 1,
            reader_stalled=gateway.coap_reader_stalled,
        )
        self._tx_wedge_detectors[mesh.id] = detector
        gateway.set_tx_wedge_probe(lambda: any(d.is_wedged() for d in self._tx_wedge_detectors.values()))
        self._background_tasks.append(
            create_supervised_task(detector.run(), component="mesh", name=f"mesh-tx-wedge-detector-{mesh.id}")
        )

    @property
    def meshes(self) -> tuple[Mesh, ...]:
        """The meshes the gateway runs, in radio order."""
        return self._meshes

    @property
    def node_registry(self) -> Any:
        """The NodeRegistry handed to ``set_node_registry``, or ``None`` before it is."""
        return self._node_registry

    @staticmethod
    async def _seed_routed_nodes_periodically(
        gateway: MeshGateway, routed_nodes: Callable[[], Awaitable[list[RoutedNode]]], mesh_id: str
    ) -> None:
        """Keep the registry a superset of what the border router routes to.

        First pass at start, so a gateway-server restart polls every routed
        node without waiting for each one to hear an advertisement and get a
        registration back; then every ``ROUTED_NODE_SEED_INTERVAL_SEC``, which
        picks up nodes re-forming after a border-router or RCP restart and routers that
        never register at all.
        """
        while True:
            seeded = gateway.seed_routed_nodes(await routed_nodes(), mesh_id)
            if seeded:
                log.info("Seeded %d routed node(s) on %s the gateway had not registered", seeded, mesh_id)
            await sleep(ROUTED_NODE_SEED_INTERVAL_SEC)

    def set_node_registry(self, registry: Any) -> None:
        """Forward the NodeRegistry to the underlying MeshGateway.

        If start() has already constructed the gateway, the registry is
        attached immediately. Otherwise it is buffered and applied during
        start() — mirrors the register_status_change_observer pattern.
        """
        self._node_registry = registry
        if self._gateway is not None:
            self._gateway.set_node_registry(registry)
        else:
            self._pending_node_registry = registry

    def device_links(self, device_id: str) -> list[MeshLink]:
        """The device's links, the active one first (``src/mesh/device_links.py``); [] before the mesh starts."""
        return self._gateway.links.links_of(device_id) if self._gateway is not None else []

    def get_reported_property(self, device_id: str, feature_set: str, prop: str) -> Any:
        """The value a device last reported for one property, or None.

        Read from the domain Node's accumulated feature data — the same twin
        the API serves — so a write path can key its shape on something the
        device itself said (its firmware version, for one) without a second
        source of truth. None when no registry is attached, the device has
        never reported, or the property has not been seen.
        """
        if self._node_registry is None:
            return None
        node = self._node_registry.get(device_id)
        if node is None:
            return None
        data = node.get_feature_data(feature_set)
        return None if data is None else data.get(prop)

    async def poll_once(self) -> int:
        """Execute a single poll cycle across all registered nodes.

        Returns the number of nodes polled. Used by dev endpoints and
        frontend e2e tests for deterministic clock control.

        Raises:
            RuntimeError: If MeshService has not been started.
        """
        if not self._gateway:
            raise RuntimeError("MeshService not started")
        await self._gateway.poll_all_once()
        return len(self._gateway.registered_nodes)

    async def advertise_once(self) -> None:
        """Send a single multicast advertisement to the network.

        Triggers node discovery without the periodic loop.
        Used by dev endpoints and frontend e2e tests.

        Raises:
            RuntimeError: If MeshService has not been started.
        """
        if not self._gateway:
            raise RuntimeError("MeshService not started")
        await self._gateway.advertise_once()

    async def get_topology(self, mode: TopologyMode = "cached") -> list[Any]:
        """Every mesh's routing graph, as one list of ``TopologyEntry``.

        The meshes' prefixes are disjoint and each one's first tier is
        parentless, so the parent pointers of the union still lead every node
        to its own border router: a depth read off it is the node's depth in
        its own mesh. Empty when the gateway runs no border router. ``mode`` is
        how fresh each graph must be: ``cached`` sweeps a Thread mesh whose last
        sweep is stale and waits seconds for it; ``background`` starts that
        sweep and answers at once with what is held.
        """
        entries: list[Any] = []
        for mesh in self._meshes:
            entries.extend(await mesh.adapter.topology_client.get_routing_graph(mode))
        return entries

    async def stop(self) -> None:
        """Stop mesh service and cancel background tasks.

        Cancels periodic discovery and polling tasks, then waits
        for graceful shutdown.
        """
        log.info("Stopping mesh service...")
        for mesh in self._meshes:
            await mesh.adapter.topology_client.close()
        orphans = self._gateway.cancel_pending_probes() if self._gateway is not None else []
        for task in self._background_tasks:
            task.cancel()
        await asyncio.gather(*self._background_tasks, *orphans, return_exceptions=True)
        # Release transport sockets explicitly. Without this, sockets
        # are reaped only at process exit; fast restart can hit
        # EADDRINUSE on UDP and similar. Best-effort: log and continue
        # so a transport-shutdown failure cannot mask the rest of stop().
        if self._rpc:
            try:
                await self._rpc.shutdown()
            except Exception:
                log.exception("Error shutting down CoAP RPC")
        if self._udp_rpc:
            try:
                await self._udp_rpc.shutdown()
            except Exception:
                log.exception("Error shutting down UDP6 RPC")
        log.info("Mesh service stopped")

    def set_poll_ingest(self, port: PollIngestPort) -> None:
        """Set where every poll is ingested (``PollIngestPort``), before or after ``start()``.

        A node's report is acknowledged only once the poll lands there; with
        none set, no report is.
        """
        self._poll_ingest = port
        if self._gateway is not None:
            self._gateway.set_poll_ingest(port)

    def set_expected_down(self, port: ExpectedDownPort) -> None:
        """Set the rules for when a node is expected to go silent (``ExpectedDownPort``), before or after ``start()``.

        With none set, every poll failure counts.
        """
        self._expected_down = port
        if self._gateway is not None:
            self._gateway.set_expected_down(port)

    def gateway_config(self) -> dict[str, Any]:
        """The gateway's own settings (a copy), or its defaults before ``start()``."""
        return self._gateway.config if self._gateway is not None else MeshGateway._default_config()

    def register_update_callback(self, callback: Callable[[TransportNodeProxy, dict[str, Any]], None]) -> None:
        """Register an observer told of every poll, after the poll is ingested.

        Args:
            callback: Function called with the node and the poll's data
                (empty for a poll that brought none). Its return value and
                any exception it raises change nothing about the poll.
        """
        if self._gateway:
            self._gateway.register_update_callback(callback)

    def register_status_change_observer(self, observer: NodeStatusChangeObserver) -> None:
        """Register a callback for ONLINE<->OFFLINE transitions.

        Forwards to the gateway if started; buffers for later forwarding if
        start() has not yet been called. Duplicate registrations are silently
        ignored (enforced in the gateway).
        """
        if self._gateway is not None:
            self._gateway.register_status_change_observer(observer)
        else:
            self._pending_status_change_observers.append(observer)

    def register_registration_observer(self, observer: RegistrationObserver) -> None:
        """Register a callback for re-registration of an already-known MAC.

        Forwards to the gateway if started; buffers for later forwarding if
        start() has not yet been called. Duplicate registrations are silently
        ignored (enforced in the gateway).
        """
        if self._gateway is not None:
            self._gateway.register_registration_observer(observer)
        else:
            self._pending_registration_observers.append(observer)

    def get_discovered_nodes(self) -> list[TransportNodeProxy]:
        """Return all currently registered mesh nodes.

        Returns:
            List of TransportNodeProxy instances representing
            discovered nodes. Empty list if gateway not initialized.
        """
        return list(self._gateway.registered_nodes.values()) if self._gateway else []

    def poll_interval_sec(self) -> float:
        """Seconds between poll cycles on the slowest mesh, read from the running gateway.

        The operator can edit a mesh's interval at runtime, so anything scaled
        to the poll cadence must read it live rather than caching a value from
        startup. A threshold scaled by it (the STUCK judgment, for one) takes
        the slowest mesh's, so no node is judged against a cadence faster than
        its own.

        Falls back to the default when the mesh is not up, so a caller never
        has to reason about a missing service.
        """
        if not self._gateway or not self._gateway.sweeps:
            return _DEFAULT_POLL_INTERVAL_SEC
        try:
            return max(float(sweep.tuning["polling_interval"]) for sweep in self._gateway.sweeps.values())
        except (TypeError, ValueError):
            return _DEFAULT_POLL_INTERVAL_SEC

    def update_tuning(self, mesh_id: str, tuning: dict[str, Any]) -> None:
        """Apply ``tuning`` to mesh ``mesh_id`` if it runs; a radio that is off takes it when it starts."""
        if self._gateway is not None and mesh_id in self._gateway.sweeps:
            self._gateway.update_config(tuning, mesh_id=mesh_id)

    def mesh_reports(self) -> list[MeshReport]:
        """Each running mesh's health, in radio order; empty before the gateway exists."""
        if not self._gateway:
            return []
        return [self._gateway.mesh_report(mesh.id, self._tx_wedged(mesh.id)) for mesh in self._meshes]

    def transport_snapshot(self) -> CoapTransportSnapshot | None:
        """The shared CoAP socket's state (``MeshDiagnosticsPort``); None before ``start()``."""
        return self._gateway.transport_snapshot() if self._gateway is not None else None

    def udp6_listener_snapshot(self) -> Udp6ListenerSnapshot | None:
        """The registration listener's state (``MeshDiagnosticsPort``); None with no listener."""
        return self._udp_rpc.listener_snapshot() if self._udp_rpc is not None else None

    def _tx_wedged(self, mesh_id: str) -> bool | None:
        """Whether mesh ``mesh_id``'s border router has stopped transmitting; ``None`` with no detector."""
        detector = self._tx_wedge_detectors.get(mesh_id)
        return detector.is_wedged() if detector is not None else None

    # ----- Node Write Operations -----

    def get_node(self, device_id: str) -> TransportNodeProxy | None:
        """Look up a mesh node by device ID (MAC address).

        Returns None if gateway not initialized or device not found.
        """
        if not self._gateway:
            return None
        return self._gateway.registered_nodes.get(device_id)

    def node_learned_sets(self, device_id: str) -> dict[str, FeatureSet]:
        """The sets learned from the bundle a node runs, by name; empty for a node that runs none."""
        if not self._gateway:
            return {}
        return self._gateway.node_learned_sets(device_id)

    def node_learned_hints(self, device_id: str) -> dict[str, Mapping[str, Any]]:
        """The spec hints of each set the node's bundle teaches, by set name."""
        if not self._gateway:
            return {}
        return self._gateway.node_learned_hints(device_id)

    def register_write_observer(self, callback: Callable[[str, str, str, Any], None]) -> None:
        """Register a callback notified on every desired property write.

        Callback receives (device_id, feature_set, prop, value).
        """
        self._write_observers.append(callback)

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
    ) -> dict[str, Any]:
        """Set a desired property on a mesh node.

        Raises ApiError(404) if device not found on mesh.
        Returns sync state dict from TransportNodeProxy.

        ``source`` is the free-form string passed to write observers
        (consumed by :py:class:`DeviceEventLog.record_command`). The four
        ``source_*`` / ``request_id`` keyword arguments are the typed
        attribution forwarded to :py:meth:`TransportNodeProxy.set_desired_property`
        and ultimately cached on :py:class:`PropertySyncState` so the
        :py:class:`PropertySyncManager` can emit DeviceEvents with correct
        provenance at every later transition. They default to ``None`` so all
        existing call sites that pass only positional arguments continue to
        work unchanged.
        """
        node = self.get_node(device_id)
        if not node:
            from src.core.devices.exceptions import MeshNodeNotFoundError

            raise MeshNodeNotFoundError(device_id)
        # A set learned from the node's bundle is not in the registry the sync
        # manager reads access from, so its property's access goes with it.
        learned = None if feature_set in get_registry().features else self.node_learned_sets(device_id).get(feature_set)
        learned_prop = learned.get_prop_by_name(prop) if learned is not None else None
        sync_state = node.set_desired_property(
            feature_set,
            prop,
            value,
            access=learned_prop.access if learned_prop is not None else None,
            source_kind=source_kind,
            source_subsystem=source_subsystem,
            source_actor=source_actor,
            client_ip=client_ip,
            auth_source=auth_source,
            request_id=request_id,
            undo_value=undo_value,
        )
        observer_failure_threshold = 3
        for observer in self._write_observers:
            observer_key = repr(observer)
            try:
                observer(device_id, feature_set, prop, value, source=source)
                self._observer_failure_counts.pop(observer_key, None)
            except Exception:
                count = self._observer_failure_counts.get(observer_key, 0) + 1
                self._observer_failure_counts[observer_key] = count
                log.exception("Error in write observer")
                if count >= observer_failure_threshold:
                    log.warning(
                        "Persistent write-observer failure: observer %s has failed %d consecutive times",
                        observer_key,
                        count,
                    )
        return sync_state.to_dict()

    def enqueue_force_read(self, mac: str, targets: Any) -> bool:
        """Enqueue a one-shot deadband-bypass read for mac.

        Returns True if the queue is configured and the request was enqueued,
        False if this gateway has no OnDemandReadQueue (no-op).
        """
        if self.on_demand_read_queue is None:
            return False
        self.on_demand_read_queue.enqueue(mac, targets)
        # Expedite the carrying poll so the forced (deadband-bypass) read returns
        # within one CoAP round-trip instead of waiting up to a full poll cycle.
        # Mirrors the post-write expedite (set_device_properties); the expedited
        # loop drains this same queue on its poll_node call. No-op if the gateway
        # is uninitialized or the MAC is unknown (request_expedited_poll guards
        # both). The pending-set dedups rapid repeats to a single poll.
        self.request_expedited_poll(mac)
        return True

    def request_expedited_poll(self, device_id: str) -> None:
        """Request an immediate poll for a device, bypassing normal poll cycle.

        Signals the dedicated expedited poll loop to wake and poll the node.
        No-op if gateway not initialized or device not found.
        """
        if not self._gateway:
            return
        self._gateway.request_expedited_poll(device_id)

    async def poll_node_and_wait(
        self,
        device_id: str,
        *,
        full_get: bool = False,
        targets: Mapping[str, list[str]] | None = None,
    ) -> bool:
        """Poll a device immediately and wait for the CoAP round-trip.

        Calls poll_node() directly (bypassing the expedited poll loop),
        waits for the response, and updates the digital twin in place.
        The caller can then read fresh values from the node's feature sets.

        Args:
            device_id: Device MAC address / ID.
            full_get: If True, send ``fget`` instead of ``get`` so the
                device returns all current property values (not just
                those that changed since the last poll).
            targets: ``{feature_name: [property_name, ...]}`` to carry on a
                plain ``get`` regardless of deadband. Handed to ``poll_node``
                as an argument, which joins them to the node's queued reads
                under the node lock — so they ride this request and not a
                concurrent sweep or expedited poll for the same node. One
                round trip, only as large as what was asked for. Exclusive
                with ``full_get``.

        Returns:
            True if the device responded, False if poll failed (timeout/error).

        Raises:
            MeshServiceUnavailableError: Mesh gateway not initialized.
            MeshNodeNotFoundError: Device not found on mesh network.
            ValueError: both ``full_get`` and ``targets`` were given (from
                ``poll_node``, which owns that contract).
        """
        from src.core.devices.exceptions import MeshNodeNotFoundError, MeshServiceUnavailableError

        if not self._gateway:
            raise MeshServiceUnavailableError("Mesh gateway not initialized")

        node = self.get_node(device_id)
        if not node:
            raise MeshNodeNotFoundError(device_id)

        result = await self._gateway.poll_node(node, full_get=full_get, targets=targets)
        return result is not None

    async def _send_cli_rpc(
        self,
        node: TransportNodeProxy,
        verb: str,
        args: list[Any],
        *,
        command: str,
        timing: MeshTiming,
    ) -> Any:
        """One CLI RPC (cmd or cmore) with the shared error translation.

        ``command`` is the CLI command being run, named in a timeout error.
        """
        from src.core.devices.exceptions import (
            MeshCommandTimeoutError,
            MeshServiceUnavailableError,
            MeshTransportError,
            MeshTransportTransientError,
        )

        assert self._rpc is not None  # send_command checks it before the first call
        # A floor only: the transport raises it to the node's own RTO budget.
        deadline = self._rpc.attempt_timeout(node.uri, _CLI_RPC_TIMEOUT_SEC, verb, timing=timing)
        try:
            return await self._rpc.send_rpc_with_timeout(
                node.uri, verb, args, timeout=_CLI_RPC_TIMEOUT_SEC, timing=timing
            )
        except (TimeoutError, aiocoap.error.ConRetransmitsExceeded) as err:
            raise MeshCommandTimeoutError(command, timeout_seconds=round(deadline, 1)) from err
        except aiocoap.error.LibraryShutdown as err:
            # The CoAP context is mid-restart (or hit a hard reset). The
            # wrapper-stable refactor in CoAPRPC.restart_context() should
            # keep this path closed, but if a future regression brings it
            # back the operator should see a meaningful 503 with a retry
            # hint, not a generic 500 "An unexpected error occurred".
            raise MeshServiceUnavailableError("CoAP transport temporarily unavailable; retry shortly") from err
        except aiocoap.error.NetworkError as err:
            # Transient transport hiccup (DNS lookup failed, host
            # unreachable, etc.) wrapped by aiocoap as NetworkError.
            # NetworkError is a sibling of LibraryShutdown, not a
            # subclass, so it needs its own catch arm. Translate to a
            # 502 Bad Gateway with a retry hint instead of leaking out
            # as a generic 500 "An unexpected error occurred".
            raise MeshTransportError(f"Transient mesh transport error: {err}; retry") from err
        except MeshTransportTransientError as err:
            # send_rpc_with_timeout translates the restart_context()
            # race window (RuntimeError/AttributeError on the wrapper's
            # _context = None gap) to MeshTransportTransientError so we
            # surface a recoverable 503 instead of an opaque 500. Mirrors
            # the LibraryShutdown handling above.
            raise MeshServiceUnavailableError("CoAP transport temporarily unavailable; retry shortly") from err

    async def send_command(self, device_id: str, command: str) -> str:
        """Send a firmware CLI command to a device via CoAP RPC.

        This bypasses the property system — it sends a direct 'cmd' RPC
        to the device and reassembles the (possibly multi-part) text response.

        Long responses are delivered in chunks: the firmware returns a
        ``[seq, more, text]`` envelope and the gateway pulls follow-up chunks
        with the ``cmore`` verb until ``more`` is false, then joins them. An
        empty chunk with ``more`` set means the answer is still to come (a
        command the node answers later): the gateway asks again every
        ``_CLI_PENDING_POLL_SEC`` for up to ``_CLI_PENDING_MAX_SEC``. Any
        other shape, a bare string included, is logged and answers ``""``.

        Args:
            device_id: Device MAC address / ID.
            command: Firmware CLI command string (e.g. "version", "help").

        Returns:
            Response string from the firmware CLI.

        Raises:
            MeshNodeNotFoundError: Device not found on mesh network.
            MeshNodeOfflineError: Device is offline.
            MeshServiceUnavailableError: RPC service not initialized.
            MeshCommandTimeoutError: The node did not answer within its CoAP budget.
        """
        from src.core.devices.exceptions import (
            MeshNodeNotFoundError,
            MeshNodeOfflineError,
            MeshServiceUnavailableError,
        )

        node = self.get_node(device_id)
        if not node:
            raise MeshNodeNotFoundError(device_id)

        if not node.online:
            raise MeshNodeOfflineError(device_id)

        if not self._rpc:
            raise MeshServiceUnavailableError("Mesh RPC service not initialized")

        # The node's own mesh's timing; a node is only ever added on a running mesh.
        sweep = self._gateway.sweeps.get(node.mesh_id) if self._gateway is not None else None
        if sweep is None:
            raise MeshServiceUnavailableError(f"{device_id} is on no running mesh")
        timing = sweep.timing

        first = await self._send_cli_rpc(node, "cmd", [command], command=command, timing=timing)

        if first is None:
            return ""

        chunk = _parse_cli_chunk(first)
        if chunk is None:
            log.warning("Unexpected cmd response shape from %s: %r", device_id, first)
            return ""

        parts, more = await _drain_cli_chunks(
            chunk,
            lambda seq: self._send_cli_rpc(node, "cmore", [seq], command=command, timing=timing),
            command,
        )

        if more:
            log.warning(
                "CLI response from %s exceeded %d chunks; returning truncated output",
                device_id,
                _CLI_MAX_RESPONSE_CHUNKS,
            )

        return "".join(parts)

    async def send_command_in_poll_slot(self, device_id: str, command: str) -> str:
        """``send_command``, sent between the node's polls and inside a poll slot.

        aiocoap carries one exchange per node at a time. A command sent while
        the node is being polled queues behind that poll while its own
        deadline runs, so a slow poll makes it report "no reply" though
        nothing was lost. This waits for the node's poll lock, then a poll
        slot, in that order, as ``MeshGateway.poll_node`` does: the deadline
        then measures the node, and a job sending to many nodes adds no load
        beyond the poll slots. A sweep skips the node while the command holds
        its lock, as it skips one still being polled.

        Use it for a job that sends to many nodes and must tell a node that
        did not answer from one that was busy. A single command an operator
        typed keeps using ``send_command``, which answers sooner.

        Raises:
            MeshServiceUnavailableError: The mesh gateway is not initialized.
            MeshNodeNotFoundError: Device not found on mesh network.
            MeshNodeOfflineError: The device was offline, or went offline while
                the command waited for its turn.
            MeshCommandTimeoutError: The node did not answer within its CoAP budget.
        """
        from src.core.devices.exceptions import MeshNodeNotFoundError, MeshServiceUnavailableError

        if not self._gateway:
            raise MeshServiceUnavailableError("Mesh gateway not initialized")
        node = self.get_node(device_id)
        if not node:
            raise MeshNodeNotFoundError(device_id)
        # The poll slots are the node's own mesh's: each mesh's sweep has its
        # own. A node on no running mesh has no sweep to share slots with.
        sweep = self._gateway.sweeps.get(node.mesh_id)
        slots: AbstractAsyncContextManager[Any] = sweep.poll_semaphore if sweep is not None else nullcontext()
        async with node.poll_lock, slots:
            return await self.send_command(device_id, command)

    def reset_node_stats(self, device_id: str) -> bool:
        """Reset poll/response counters for a mesh node.

        Returns True if node found and reset, False otherwise.
        """
        node = self.get_node(device_id)
        if not node:
            return False
        node.poll_count = 0
        node.response_count = 0
        node.failed_polls = 0
        return True

    def clear_sync_states(self, device_id: str) -> None:
        """Clear all property sync states for a mesh node.

        Used when entering detached mode to cancel pending property syncs.
        No-op if device not found.
        """
        node = self.get_node(device_id)
        if not node:
            return
        node._sync_manager.clear_all_sync_states()

    def seed_sync_states(self, device_id: str, states: dict[str, dict[str, Any]]) -> None:
        """Install restored sync states onto a mesh node. No-op if not found.

        The counterpart to :meth:`clear_sync_states`, used when a device leaves
        detached mode. Existing live entries win over seeded ones, so a target
        an operator set while the device was detached is not overwritten by the
        older value the table remembers.
        """
        node = self.get_node(device_id)
        if not node:
            return
        node._sync_manager.seed_states(states)

    def clear_all_sync_states(self) -> int:
        """Clear property sync states for every registered mesh node.

        The fleet-wide counterpart to :meth:`clear_sync_states`. Used by the
        dev gateway-state reset so a pending sync from one test cannot leave
        the next one looking at a device that is perpetually "syncing".

        Returns:
            The number of nodes whose sync states were cleared.
        """
        nodes = self.get_discovered_nodes()
        for node in nodes:
            node._sync_manager.clear_all_sync_states()
        return len(nodes)

    def clear_all_offline_backoff(self) -> int:
        """Make every OFFLINE node eligible for a poll on the next cycle.

        An OFFLINE node is skipped until ``offline_timeout`` (30 s) has passed
        since its last attempt, which is right in production — a dead radio
        should not be re-polled every cycle — and wrong for a test harness that
        drives the clock itself. There, the 30 s is dozens of tests during
        which the node is never even contacted, so it cannot come back no
        matter how healthy it is.

        This does not fake connectivity: status still only becomes ONLINE when
        the node actually answers. It just drops the wait before asking.

        Returns:
            The number of nodes whose backoff was cleared.
        """
        cleared = 0
        for node in self.get_discovered_nodes():
            if not node.online:
                node.last_poll_attempt_monotonic = 0.0
                cleared += 1
        return cleared

    def set_node_detached(self, device_id: str, *, is_detached: bool) -> None:
        """Mirror NodeConfig.is_detached onto the transport proxy.

        Called by ``toggle_detached`` so the polling and ingestion paths
        can suppress property-sync enforcement for detached devices.
        No-op if the gateway has not started or the device is not yet
        registered — the value will be re-applied on the next toggle and
        a future startup-hydration pass can close the restart-window gap.
        """
        node = self.get_node(device_id)
        if not node:
            return
        node.is_detached = is_detached

    def set_needs_full_read(self, mac: str) -> None:
        """Arm the transport proxy for *mac* so the next poll issues a full fget.

        Uses the gateway's ``registered_nodes`` dict and the proxy's
        ``needs_full_read`` attribute. No-op if the MAC is
        not currently registered (proxy already gone or device was silent).
        """
        if not self._gateway:
            return
        node = self._gateway.registered_nodes.get(mac)
        if node is not None:
            node.needs_full_read = True

    def release_node(self, mac: str) -> None:
        """Satisfies MeshServicePort.release_node; see MeshGateway.release_node."""
        if self._gateway:
            self._gateway.release_node(mac)
