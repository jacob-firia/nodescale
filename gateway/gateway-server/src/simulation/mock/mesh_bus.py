# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""In-memory mock RPC classes for the mock-mesh runtime.

Provides drop-in replacements for CoAPRPC and UDP6RPC that route messages
through an in-memory bus instead of real sockets, so the gateway and the mock
fleet run in one process with no radio hardware.

This lives in ``src/simulation`` (not ``tests/``) because the mock mesh is a
*production* feature of the demo product: the deployed demo gateway image runs
the mock fleet as its mesh by default (``src/cli/serve/run.py`` patches these
classes in before the app imports whenever the resolved ``BORDER_ROUTER`` is
``mock``, which is the demo product's default), and the image ships ``src/`` but
not ``tests/``. Local dev entry points use the same classes.

Architecture:
    Gateway and mock nodes share the same InMemoryMeshBus singleton.
    Messages are routed in-memory with no actual network I/O.
"""

import asyncio
import errno as _errno
import logging
from collections.abc import Callable
from typing import Any, Optional, cast

import aiocoap.error
import cbor2

from src.core.shared import clock
from src.mesh.observability_decorators import log_coap_rpc
from src.mesh.transport_health import Udp6ListenerSnapshot
from src.mesh.wire import ADVERTISE_PORT, COAP_PORT, REGISTER_PORT
from src.simulation.sim_random import sim_rng

log = logging.getLogger(__name__)

CBOR_CONTENT_FORMAT = 60


# Re-export so call-sites can import MockRpcError alongside the bus classes.
# Its canonical home is ``src.simulation.mock.core`` so mock-fleet handlers
# can raise it without importing this transport module.
from src.simulation.mock.core.base_node import MockRpcError as MockRpcError  # noqa: E402


def _is_successful_coap_code(code: int) -> bool:
    """Return True for CoAP success codes (class 2.xx).

    CoAP codes are an 8-bit composite: ``class << 5 | detail``. Class 2
    (success) covers 64..95 inclusive (2.00..2.31). The 0 (Empty) code is
    not used for responses; treat anything outside 2.xx as a failure.
    """
    return 64 <= code <= 95


def _coap_code_name(code: int) -> str:
    """Return the canonical CoAP code name (e.g. ``4.04 Not Found``).

    Looks up the matching ``aiocoap.Code`` enum member when one exists,
    otherwise returns the ``class.detail`` string. The result feeds into
    ``MeshNodeRpcError.code_name`` so the HTTP error handler can surface
    a meaningful Title to operators.
    """
    import aiocoap

    try:
        return aiocoap.Code(code).name_printable
    except ValueError:
        return f"{code >> 5}.{code & 0x1F:02d}"


class InMemoryMeshBus:
    """Singleton in-memory message bus for mock mesh networking.

    Routes CoAP and UDP messages between gateway and mock nodes without
    actual network I/O. Both sides register their endpoints with the bus.
    """

    _instance: Optional["InMemoryMeshBus"] = None

    def __init__(self) -> None:
        self._coap_endpoints: dict[tuple[str, int], MockCoAPRPC] = {}
        self._udp_endpoints: dict[tuple[str, int], MockUDP6RPC] = {}
        self._multicast_listeners: list[MockUDP6RPC] = []

    @classmethod
    def get_instance(cls) -> "InMemoryMeshBus":
        if cls._instance is None:
            cls._instance = cls()
            log.info("[MockBus] Created in-memory mesh bus")
        return cls._instance

    @classmethod
    def reset(cls) -> None:
        """Reset singleton (for testing)."""
        cls._instance = None

    def register_coap(self, bind: tuple[str, int], rpc: "MockCoAPRPC") -> None:
        """Register a CoAP endpoint."""
        normalized = self._normalize_addr(bind)
        self._coap_endpoints[normalized] = rpc
        log.debug(f"[MockBus] Registered CoAP endpoint: {normalized}")

    def register_udp(self, bind: tuple[str, int], rpc: "MockUDP6RPC", *, is_multicast: bool = False) -> None:
        """Register a UDP endpoint."""
        normalized = self._normalize_addr(bind)
        self._udp_endpoints[normalized] = rpc
        if is_multicast:
            self._multicast_listeners.append(rpc)
        log.debug(f"[MockBus] Registered UDP endpoint: {normalized}, multicast={is_multicast}")

    def unregister_coap(self, bind: tuple[str, int]) -> None:
        """Remove a CoAP endpoint — the in-memory analogue of closing a socket.

        A swapped-out node calls this from ``MockCoAPRPC.shutdown()`` so its
        address goes silent: a later poll to it misses (``get_coap_endpoint``
        returns ``None`` -> ``send_rpc`` raises ``TimeoutError``) and the gateway
        marks it offline, exactly as a departed real node would. Without this, a
        torn-down node's entry would linger and keep answering, and a fleet swap
        would never sever the outgoing fleet. Idempotent.
        """
        normalized = self._normalize_addr(bind)
        if self._coap_endpoints.pop(normalized, None) is not None:
            log.debug(f"[MockBus] Unregistered CoAP endpoint: {normalized}")

    def unregister_udp(self, bind: tuple[str, int]) -> None:
        """Remove a UDP endpoint and drop it from the multicast listener set.

        The registration/advertisement-plane mirror of :meth:`unregister_coap`: a
        departed node must also stop receiving the gateway's multicast
        advertisement, so it can no longer re-register itself after a fleet swap.
        Idempotent.
        """
        normalized = self._normalize_addr(bind)
        endpoint = self._udp_endpoints.pop(normalized, None)
        if endpoint is not None:
            self._multicast_listeners = [m for m in self._multicast_listeners if m is not endpoint]
            log.debug(f"[MockBus] Unregistered UDP endpoint: {normalized}")

    def _normalize_addr(self, addr: tuple[str, int]) -> tuple[str, int]:
        """Normalize address for consistent lookup.

        Converts all loopback variants (127.0.0.1, ::, ::1) to ::1 for
        consistent registration and lookup across IPv4/IPv6.
        """
        host = addr[0]
        # Normalize IPv4 loopback to IPv6 loopback
        if host == "127.0.0.1" or host == "localhost":
            host = "::1"
        # Normalize wildcard to loopback (for local dev)
        if host == "::":
            host = "::1"
        # Remove brackets and interface suffix
        host = host.replace("[", "").replace("]", "")
        if "%" in host:
            host = host.split("%")[0]
        return (host, addr[1])

    def get_coap_endpoint(self, host: str, port: int) -> Optional["MockCoAPRPC"]:
        """Look up a CoAP endpoint by its exact (normalized) address.

        Address-per-node parity with real hardware puts every node on port 5683 at its own
        ``fd00::k`` address, so the lookup matches host AND port. There is no
        port-only fallback: with many nodes sharing port 5683 it would return an
        arbitrary neighbour, and on a fleet swap that is phantom-data
        aliasing — a poll to a departed node must miss (and the
        gateway mark it offline), not silently alias onto a live one.
        """
        return self._coap_endpoints.get(self._normalize_addr((host, port)))

    def get_udp_endpoint(self, host: str, port: int) -> Optional["MockUDP6RPC"]:
        """Look up UDP endpoint by address."""
        normalized = self._normalize_addr((host, port))
        endpoint = self._udp_endpoints.get(normalized)
        if not endpoint:
            for addr, ep in self._udp_endpoints.items():
                if addr[1] == port:
                    return ep
        return endpoint

    def get_multicast_listeners(self) -> list["MockUDP6RPC"]:
        """Get all UDP endpoints listening for multicast."""
        return self._multicast_listeners.copy()


class MockSite:
    """Mock aiocoap resource.Site for compatibility."""

    def __init__(self) -> None:
        self._resources: dict[tuple[str, ...], Any] = {}

    def add_resource(self, path: list[str], resource: Any) -> None:
        """Add a resource at the given path."""
        self._resources[tuple(path)] = resource
        log.debug(f"[MockSite] Added resource at /{'/'.join(path)}")

    def get_resource(self, path: tuple[str, ...]) -> Optional[Any]:
        """Get resource at path."""
        return self._resources.get(path)


class MockCoAPRPC:
    """In-memory CoAP RPC - drop-in replacement for CoAPRPC.

    Routes messages through InMemoryMeshBus instead of real sockets.
    """

    # Capability marker read by the mock fleet (``network.py``) off whatever
    # class is bound to ``CoAPRPC`` at runtime: when this is the in-memory mock,
    # an "address" is a dict key, so each node can take its own ``fd00::k`` on
    # port 5683 with no socket and no loopback provisioning. The real
    # ``CoAPRPC`` has no such attribute, so ``getattr(..., False)`` keeps the
    # real-socket path on its existing ``("::1", port+index)`` binds.
    _IN_MEMORY = True

    def __init__(self, bind: Optional[tuple[str, int]] = None) -> None:
        self._bind = bind or ("::", COAP_PORT)
        self._rpc_handlers: dict[str, Callable[..., Any]] = {}
        self.site = MockSite()
        # Same shape as the real ``CoAPRPC.traffic_logger`` (Optional[Any]
        # there too) — attached later by ``MeshService.start()`` so the
        # ``@log_coap_rpc`` decorator on ``send_rpc`` has somewhere to land
        # its ``req``/``resp`` events. Tests set this directly.
        self.traffic_logger: Optional[Any] = None
        self.listen_port = self._bind[1]

        # When True, every inbound RPC against this endpoint is rejected with
        # an aiocoap NetworkError wrapping OSError(ECONNREFUSED), mirroring the
        # production path that fires after a node restart leaves a stale port.
        # Driven by ``MockNode.simulate_port_closed()`` (and the e2e
        # ``NodeHandle.simulate_port_closed()`` verb that wraps it).
        self._port_closed = False

        # Deadline for a *bounded* closure (``close_port(duration_sec=...)``).
        # None means the closure, if any, is open-ended. Enforced lazily by
        # ``port_is_closed()`` rather than by a scheduled task: under the
        # TestClock a wake-up either never fires or fires instantly, so the
        # only honest reading is "has the clock passed the deadline yet".
        self._port_closed_until: float | None = None

        # When True, every inbound RPC against this endpoint raises a bare
        # ``aiocoap.error.NetworkError`` with no OSError cause-chain. This
        # mirrors the transient transport hiccup path (DNS failure, host
        # unreachable, etc.) that ``MeshService.send_command`` translates
        # to ``MeshTransportError`` (HTTP 502). Distinct from the ECONNREFUSED
        # path above, which carries an OSError(ECONNREFUSED) __cause__ that
        # the gateway's stuck-transport fast path keys off of.
        self._unreachable = False

        # Countdown of responses to LOSE after the node handler has fully
        # executed. Unlike close_port/mark_unreachable (which reject the
        # REQUEST before it reaches the node), this models a lost RESPONSE:
        # the node applies desired properties and advances its differential
        # snapshot, but the gateway sees a timeout. This is the firmware
        # lost-diff failure mode behind the verify-freshness fix — firmware
        # folds reported values into its snapshot on response encode, so a
        # dropped response means those values are never re-reported.
        # Driven by ``MockNode.simulate_response_loss()`` (and the e2e
        # ``NodeHandle.simulate_response_loss()`` verb that wraps it).
        self._drop_responses = 0

        # When True, this endpoint's *own socket reader* is dead: requests it
        # sends still leave, the peer still processes them, and no response is
        # ever delivered back. Set on the gateway's client RPC (not on a node)
        # to model an ICMPv6 error stopping the shared CoAP socket's reader:
        # the whole fleet goes silent at once while the poll loop happily
        # keeps transmitting.
        #
        # Distinct from _drop_responses, which is per-node, counted, and models
        # a lost datagram. This one is fleet-wide, permanent, and models a
        # gateway-side fault — the difference the corroboration gate could not
        # see and the recvq signal can.
        self._reader_dead = False

        # Link quality for RPCs addressed TO this endpoint. Off by default:
        # every existing test runs over a perfect wire, and a mesh that only
        # ever behaves perfectly is the one thing the field is not. Set via
        # ``set_link_quality()``. Draws come from ``sim_rng``, so a run with
        # a fixed seed loses and delays the same packets every time — and no
        # draw is taken while the knobs are off, so enabling loss on one node
        # cannot shift the random stream any other test depends on.
        self._loss_rate = 0.0
        self._delay_range: Optional[tuple[float, float]] = None

        # Responses this link has eaten since it was last configured. Reset by
        # set_link_quality so a test can measure one window, and readable so a
        # failure can say "the link dropped 4 of 10" instead of leaving the
        # reader to infer it from a timeout.
        self._link_losses = 0

        self.site.add_resource(["rpc"], self._MockRpcResource(self._rpc_handlers))

    def close_port(self, *, duration_sec: float | None = None) -> None:
        """Mark this endpoint's port as closed.

        After this call, every RPC routed to this endpoint via the in-memory
        bus raises ``aiocoap.error.NetworkError`` whose ``__cause__`` is
        ``OSError(errno.ECONNREFUSED, ...)`` — the same exception shape
        production aiocoap raises when ICMPv6 Port Unreachable comes back
        from the kernel. Used by ``MockNode.simulate_port_closed()`` to
        exercise the stuck-transport fast path in e2e tests.

        ``duration_sec`` bounds the closure: the port reopens once the clock
        passes the deadline. Omit it for a closure that lasts until
        ``open_port()``. A bounded closure is what models the field case
        where a node rejoins the PAN and refuses connections only until its
        listener is back up.
        """
        self._port_closed = True
        self._port_closed_until = None if duration_sec is None else clock.epoch() + duration_sec

    def open_port(self) -> None:
        """Reopen the port and cancel any pending closure deadline."""
        self._port_closed = False
        self._port_closed_until = None

    def port_is_closed(self) -> bool:
        """Is the port closed right now? Ends an expired bounded closure.

        Read this rather than ``_port_closed`` directly: the raw attribute
        does not know about the deadline, so a reader that consults it keeps
        refusing traffic forever after the window has elapsed.
        """
        if self._port_closed_until is not None and clock.epoch() >= self._port_closed_until:
            self._port_closed = False
            self._port_closed_until = None
        return self._port_closed

    def mark_unreachable(self) -> None:
        """Mark this endpoint as unreachable for transient-transport tests.

        After this call, every RPC routed to this endpoint via the in-memory
        bus raises a bare ``aiocoap.error.NetworkError`` (no OSError cause).
        This is the shape ``MeshService.send_command`` translates to
        ``MeshTransportError`` -> HTTP 502. Used by
        ``MockNode.simulate_unreachable()`` to drive the unreachable-node e2e test.
        """
        self._unreachable = True

    def kill_reader(self) -> None:
        """Stop delivering *any* inbound response to this endpoint.

        Outbound still works, which is the whole character of the fault: from
        the gateway's side every node times out simultaneously while nothing
        about the radio, the nodes, or the send path is wrong.
        """
        self._reader_dead = True

    def revive_reader(self) -> None:
        """Undo kill_reader() — what a CoAP context rebuild achieves in production."""
        self._reader_dead = False

    def drop_responses(self, count: int = 1) -> None:
        """Lose the next ``count`` RPC responses AFTER the handler executes.

        The node processes the request completely — desired properties are
        applied and its differential snapshot advances — but the caller sees
        a ``TimeoutError``, exactly what production aiocoap raises when the
        response datagram is lost on the mesh: the write applied on-node, the
        diff-carrying response vanished, and the node does not re-report the
        property, which is unchanged since.
        """
        self._drop_responses += count

    def set_link_quality(
        self,
        *,
        loss_rate: float = 0.0,
        delay_range: Optional[tuple[float, float]] = None,
    ) -> None:
        """Make the link to this endpoint lossy, slow, or both.

        ``loss_rate`` is the probability that any one response is lost after
        the node has fully processed the request — the same semantics as
        ``drop_responses()``, rolled per RPC instead of counted down. A
        deterministic ``drop_responses()`` countdown still takes precedence.

        ``delay_range`` is ``(min, max)`` seconds of transit delay, drawn
        uniformly per RPC and slept on the injectable clock — so under the
        TestClock it costs nothing and under the real clock it is real.

        Pass ``loss_rate=0.0, delay_range=None`` to restore a perfect wire.
        """
        if not 0.0 <= loss_rate <= 1.0:
            msg = f"loss_rate must be in [0, 1], got {loss_rate}"
            raise ValueError(msg)
        if delay_range is not None:
            lo, hi = delay_range
            if lo < 0 or hi < lo:
                msg = f"delay_range must be (min, max) with 0 <= min <= max, got {delay_range}"
                raise ValueError(msg)
        self._loss_rate = loss_rate
        self._delay_range = delay_range
        self._link_losses = 0

    @classmethod
    async def create_server(cls, bind: Optional[tuple[str, int]] = None) -> "MockCoAPRPC":
        """Create a mock CoAP server."""
        if bind is None:
            bind = ("::", COAP_PORT)
        instance = cls(bind)
        InMemoryMeshBus.get_instance().register_coap(bind, instance)
        log.info(f"[MockCoAP] Created server on {bind}")
        return instance

    @classmethod
    async def create_client(cls) -> "MockCoAPRPC":
        """Create a mock CoAP client."""
        instance = cls()
        log.debug("[MockCoAP] Created client")
        return instance

    def register_handler(self, func_name: str, handler: Callable[..., Any]) -> None:
        """Register an RPC handler."""
        self._rpc_handlers[func_name] = handler
        log.debug(f"[MockCoAP] Registered handler: {func_name}")

    @log_coap_rpc
    async def send_rpc(
        self,
        destination_uri: str,
        func_name: str,
        args: list[Any],
        timeout: float = 10.0,
        _response_expected: bool = True,  # noqa: FBT001, FBT002
    ) -> Any:
        """Send RPC through in-memory bus.

        Decorated with ``@log_coap_rpc`` to mirror real ``CoAPRPC.send_rpc``
        (see ``src/mesh/coap_rpc.py``). Without the decorator the mock would
        silently bypass the traffic ring buffer's ``req``/``resp`` events,
        which is what surfaces the ``code`` and ``payload_size`` fields the
        Traffic Logs page renders. Mock parity with production is essential
        so visual checks of the observability stack on mock-mesh dev
        gateways match what operators see on real hardware.
        """
        host, port = self._parse_coap_uri(destination_uri)
        bus = InMemoryMeshBus.get_instance()
        endpoint = bus.get_coap_endpoint(host, port)

        if not endpoint:
            log.warning(f"[MockCoAP] No endpoint for {destination_uri}")
            raise TimeoutError(f"No mock endpoint: {destination_uri}")

        # Honour close_port() — emulate ICMPv6 Port Unreachable + aiocoap
        # NetworkError wrapping. The cause-chain shape matches the real path
        # so stuck_transport_errno() detects it identically.
        if endpoint.port_is_closed():
            inner = OSError(_errno.ECONNREFUSED, "Connection refused")
            wrapped = aiocoap.error.NetworkError(str(inner))
            wrapped.__cause__ = inner
            raise wrapped

        # Honour mark_unreachable() — emulate a transient mesh transport
        # hiccup (DNS lookup failed, host unreachable, etc.) that aiocoap
        # surfaces as a bare NetworkError (no OSError cause-chain). This is
        # the shape that ``MeshService.send_command`` translates to
        # ``MeshTransportError`` -> HTTP 502.
        if endpoint._unreachable:
            raise aiocoap.error.NetworkError(f"Host unreachable: {destination_uri}")

        # Transit delay, if this link has one. Before dispatch, because the
        # request is what is in flight; the TestClock makes it free.
        if endpoint._delay_range is not None:
            lo, hi = endpoint._delay_range
            await clock.sleep(sim_rng.uniform(lo, hi))

        rpc_resource = endpoint.site.get_resource(("rpc",))
        if not rpc_resource:
            raise RuntimeError(f"No /rpc resource on endpoint {destination_uri}")

        payload = cbor2.dumps([func_name, args])
        mock_request = _MockRequest(payload, destination_uri)

        try:
            response = await asyncio.wait_for(rpc_resource.render_post(mock_request), timeout=timeout)
        except TimeoutError as err:
            raise TimeoutError(f"Mock RPC timeout: {destination_uri}") from err

        # Honour kill_reader() — the request was sent and the node answered;
        # our own socket reader is dead, so the answer is never read. Checked
        # after the handler runs so node-side state advances exactly as it
        # does in the field.
        if self._reader_dead:
            raise TimeoutError(f"Mock RPC response never read (reader dead): {destination_uri}")

        # Honour drop_responses() — the handler above has fully executed
        # (desired applied, differential snapshot advanced) but the response
        # is lost in transit. Production shape: asyncio.TimeoutError from
        # send_rpc_with_timeout's wait_for.
        if endpoint._drop_responses > 0:
            endpoint._drop_responses -= 1
            raise TimeoutError(f"Mock RPC response lost: {destination_uri}")

        # Honour set_link_quality(loss_rate=...) — the same lost-response
        # shape, rolled rather than counted. Short-circuits before the draw
        # when the link is clean, so an unconfigured node never touches the
        # random stream.
        if endpoint._loss_rate > 0.0 and sim_rng.random() < endpoint._loss_rate:
            endpoint._link_losses += 1
            raise TimeoutError(f"Mock RPC response lost (link): {destination_uri}")

        # Surface non-success CoAP response codes as MeshNodeRpcError, the
        # same exception real CoAPRPC.send_rpc raises in this case. This
        # keeps the e2e mock parity with real aiocoap so tests that exercise
        # the 4.xx -> HTTP 422 / 5.xx -> HTTP 502 mapping work end-to-end.
        if not _is_successful_coap_code(response.code):
            from src.core.devices.exceptions import MeshNodeRpcError

            raise MeshNodeRpcError(
                code=response.code,
                code_name=_coap_code_name(response.code),
                payload=response.payload,
                uri=destination_uri,
                func_name=func_name,
            )

        if response.payload:
            return cbor2.loads(response.payload)
        return None

    async def send_post(
        self,
        destination_uri: str,
        path: str,
        payload: bytes,
        _content_format: int = CBOR_CONTENT_FORMAT,
    ) -> tuple[int, bytes]:
        """Send POST through in-memory bus (for file transfer)."""
        host, port = self._parse_coap_uri(destination_uri)
        bus = InMemoryMeshBus.get_instance()
        endpoint = bus.get_coap_endpoint(host, port)

        if not endpoint:
            raise TimeoutError(f"No mock endpoint: {destination_uri}")

        path_parts = tuple(p for p in path.strip("/").split("/") if p)
        resource = endpoint.site.get_resource(path_parts[:1])

        if not resource:
            return (132, b"")  # 4.04 NOT_FOUND

        mock_request = _MockRequest(payload, destination_uri, path_parts)

        if hasattr(resource, "render"):
            response = await resource.render(mock_request)
        elif hasattr(resource, "render_post"):
            response = await resource.render_post(mock_request)
        else:
            return (132, b"")

        return (
            int(response.code) if hasattr(response, "code") else 68,
            response.payload or b"",
        )

    def _parse_coap_uri(self, uri: str) -> tuple[str, int]:
        """Parse coap://[host]:port/path into (host, port)."""
        uri = uri.replace("coap://", "")
        if uri.startswith("["):
            bracket_end = uri.find("]")
            host = uri[1:bracket_end]
            rest = uri[bracket_end + 1 :]
            if rest.startswith(":"):
                port_str = rest[1:].split("/")[0]
                port = int(port_str) if port_str else COAP_PORT
            else:
                port = COAP_PORT
        else:
            parts = uri.split(":")
            host = parts[0]
            port = int(parts[1].split("/")[0]) if len(parts) > 1 else COAP_PORT
        return (host, port)

    def attempt_timeout(
        self,
        destination_uri: str,  # noqa: ARG002
        configured: float,
        func_name: str,  # noqa: ARG002
        *,
        probe: bool = False,  # noqa: ARG002
        timing: Any = None,  # noqa: ARG002
    ) -> float:
        """Mirror CoAPRPC.attempt_timeout: the mock has no transport budget of its own."""
        return configured

    async def send_rpc_with_timeout(
        self,
        destination_uri: str,
        func_name: str,
        args: list[Any],
        timeout: float,
        *,
        response_expected: bool = True,
        probe: bool = False,  # noqa: ARG002 -- signature parity; the in-memory bus has no probe wait
        timing: Any = None,  # noqa: ARG002 -- nor a mesh timing
    ) -> Any:
        """Mirror CoAPRPC.send_rpc_with_timeout for the in-memory mock.

        Production CoAPRPC owns the create_task / wait_for / cancel-on-timeout
        dance plus the restart-context race translation. The e2e harness uses
        MockCoAPRPC, so the mock has to expose the same surface area or
        poll_node / send_command will AttributeError. Mirrors the helper's
        contract: translates RuntimeError/AttributeError (a torn-down context
        path) into MeshTransportTransientError.
        """
        from src.core.devices.exceptions import MeshTransportTransientError

        task = asyncio.create_task(
            self.send_rpc(
                destination_uri,
                func_name,
                args,
                timeout=timeout,
                _response_expected=response_expected,
            )
        )
        try:
            return await asyncio.wait_for(task, timeout=timeout)
        except (RuntimeError, AttributeError) as err:
            raise MeshTransportTransientError("CoAP context restart in progress") from err
        finally:
            if not task.done():
                task.cancel()
                # Reap with wait(), not `suppress(CancelledError): await task`.
                # Suppress cannot tell the helper's cancellation from our own: if
                # this coroutine is cancelled while awaiting the helper, suppress
                # eats the cancellation aimed at us, we carry on, and whoever
                # awaited us waits forever. wait() raises neither.
                await asyncio.wait({task})

    async def restart_context(self) -> None:
        """Mirror CoAPRPC.restart_context for the in-memory mock.

        Real ``restart_context`` opens a brief ``self._context = None``
        race window, then rebuilds the inner aiocoap context. For the
        in-memory mock there is no socket to rebuild, so this is a no-op
        — but it must exist or ``MeshGateway._perform_context_reset()``
        AttributeErrors and the e2e gate-on-503 test can't run.
        """
        log.debug("[MockCoAP] restart_context (no-op)")

    async def shutdown(self) -> None:
        """Shutdown: unregister this endpoint so its address goes silent.

        The real ``CoAPRPC.shutdown`` closes the socket; the in-memory analogue
        is to drop the bus endpoint, so a poll to a torn-down node misses instead
        of aliasing onto whatever still answers at that address. This is what lets
        a fleet swap actually sever the departing fleet. Guarded on
        a live bus instance so teardown never resurrects one.
        """
        bus = InMemoryMeshBus._instance
        if bus is not None:
            bus.unregister_coap(self._bind)
        log.debug("[MockCoAP] Shutdown")

    class _MockRpcResource:
        """Mock RPC resource that dispatches to handlers."""

        def __init__(self, handlers: dict[str, Callable[..., Any]]) -> None:
            self._handlers = handlers

        async def render_post(self, request: "_MockRequest") -> "_MockResponse":
            try:
                data = cast("list[Any]", cbor2.loads(request.payload))
                func_name, args = data

                if func_name in self._handlers:
                    result = await self._handlers[func_name](request, args)
                    if result is not None:
                        return _MockResponse(68, cbor2.dumps(result))
                    return _MockResponse(68, b"")
                log.warning(f"[MockRPC] No handler for {func_name}")
                return _MockResponse(132, b"")

            except MockRpcError as err:
                # Handler signalled a non-success CoAP response (e.g. 4.04
                # for an unknown verb). Surface the requested code/payload
                # so MockCoAPRPC.send_rpc can raise MeshNodeRpcError, just
                # as real aiocoap would against a real device.
                return _MockResponse(err.code, err.payload)

            except ConnectionError:
                # ConnectionError means the mock node is offline.
                # Propagate as TimeoutError to simulate an unreachable node
                # (on a real network, an offline node causes an RPC timeout).
                raise TimeoutError("Mock node offline") from None

            except Exception:
                log.exception("[MockRPC] Handler error")
                return _MockResponse(160, b"internal error")


class MockUDP6RPC:
    """In-memory UDP6 RPC - drop-in replacement for UDP6RPC.

    Routes messages through InMemoryMeshBus instead of real sockets.
    """

    def __init__(self, bind: Optional[tuple[str, int]] = None) -> None:
        self._bind = bind or ("::", ADVERTISE_PORT)
        self._rpc_handlers: dict[str, list[Callable[..., Any]]] = {}
        self._mock_transport = None
        self._background_tasks: set[asyncio.Task[Any]] = set()
        # Listener-health bookkeeping mirroring the real ``UDP6RPC``. The
        # production class flips ``_listener_dead`` from inside its inner
        # ``_UDP6ServerProtocol.connection_lost`` and the gateway's
        # ``_udp6_watchdog_loop`` reads it to decide whether to call
        # ``restart_listener``. The mock has no real socket so it exposes the
        # same surface for parity with production callers (the watchdog,
        # the diag handler, e2e tests that simulate a kernel-side death).
        self._listener_dead: bool = False
        self._last_registration_received_at: Optional[float] = None
        # Multicast/interface bookkeeping is not used by the mock but is
        # preserved so ``restart_listener`` reads symmetric attributes.
        self._reuse_addr: bool = False
        self._interface: Optional[str] = None
        self._multicast_group: Optional[str] = None

    @classmethod
    async def create_server(
        cls,
        bind: tuple[str, int] = ("::", ADVERTISE_PORT),
        *,
        reuse_addr: bool = False,
        interface: Optional[str] = None,
        multicast_group: Optional[str] = None,
    ) -> "MockUDP6RPC":
        """Create a mock UDP6 server."""
        instance = cls(bind)
        instance._reuse_addr = reuse_addr
        instance._interface = interface
        instance._multicast_group = multicast_group
        is_multicast = bool(multicast_group) or bind[0].startswith("ff")
        InMemoryMeshBus.get_instance().register_udp(bind, instance, is_multicast=is_multicast)
        log.info(f"[MockUDP6] Created server on {bind}, multicast={is_multicast}")
        return instance

    @classmethod
    async def create_client(cls) -> "MockUDP6RPC":
        """Create a mock UDP6 client."""
        return cls()

    @classmethod
    async def create_with_mock_transport(cls, mock_transport: Any) -> "MockUDP6RPC":
        """Create with mock transport (compatibility)."""
        instance = cls()
        instance._mock_transport = mock_transport
        return instance

    def register_handler(self, func_name: str, handler: Callable[..., Any]) -> None:
        """Register an RPC handler. Multiple handlers per function are supported."""
        if func_name not in self._rpc_handlers:
            self._rpc_handlers[func_name] = []
        self._rpc_handlers[func_name].append(handler)
        log.debug(f"[MockUDP6] Registered handler: {func_name} (total: {len(self._rpc_handlers[func_name])})")

    async def send_rpc(
        self,
        destination_uri: str,
        func_name: str,
        args: list[Any],
        *,
        multicast: bool = False,
        interface: Optional[str] = None,  # noqa: ARG002 — one bus, no interfaces
        source: Optional[str] = None,  # noqa: ARG002 — the bus replies to the bind address
    ) -> None:
        """Send RPC through in-memory bus (fire-and-forget).

        Takes the real transport's ``interface`` and ``source`` so a mock mesh
        runs with the advertisement pinned exactly as a radio gateway would;
        the bus has one segment and one address per endpoint, so both are moot.
        """
        host, port = self._parse_udp_uri(destination_uri)
        bus = InMemoryMeshBus.get_instance()

        payload = cbor2.dumps([func_name, args])

        if multicast or host.startswith("ff"):
            listeners = bus.get_multicast_listeners()
            log.debug(f"[MockUDP6] Multicast {func_name} to {len(listeners)} listeners")
            # For multicast, pass sender's address as remote_addr so receivers can reply
            sender_addr = self._bind
            for listener in listeners:
                if listener is not self:
                    await self._deliver_to_handler(listener, payload, sender_addr)
        else:
            endpoint = bus.get_udp_endpoint(host, port)
            if endpoint:
                # For unicast, pass sender's address as remote_addr
                await self._deliver_to_handler(endpoint, payload, self._bind)
            else:
                log.debug(f"[MockUDP6] No endpoint for {destination_uri}")

    async def _deliver_to_handler(self, endpoint: "MockUDP6RPC", payload: bytes, remote_addr: tuple[str, int]) -> None:
        """Deliver message to endpoint's handlers."""
        try:
            data = cast("list[Any]", cbor2.loads(payload))
            func_name, args = data

            handlers = endpoint._rpc_handlers.get(func_name, [])
            for handler in handlers:
                task = asyncio.create_task(handler(remote_addr, args))
                self._background_tasks.add(task)
                task.add_done_callback(self._background_tasks.discard)
        except Exception:
            log.exception("[MockUDP6] Delivery error")

    def _parse_udp_uri(self, uri: str) -> tuple[str, int]:
        """Parse udp://[host]:port into (host, port)."""
        uri = uri.replace("udp6://", "").replace("udp://", "")
        if uri.startswith("["):
            bracket_end = uri.find("]")
            host = uri[1:bracket_end]
            rest = uri[bracket_end + 1 :]
            port = int(rest[1:]) if rest.startswith(":") else ADVERTISE_PORT
        else:
            if ":" in uri and uri.count(":") == 1:
                host, port_str = uri.rsplit(":", 1)
                port = int(port_str)
            else:
                host = uri
                port = ADVERTISE_PORT
        return (host, port)

    def get_registration_endpoint(self) -> "Optional[MockUDP6RPC]":
        """The gateway's registration endpoint on this bus, or None.

        Lives here rather than in the caller because the port depends on
        ``MESH_UDP_PORT`` and the bus's address normalisation, both of which
        are this module's business.
        """
        import os

        port = int(os.environ.get("MESH_UDP_PORT", REGISTER_PORT))
        return InMemoryMeshBus.get_instance().get_udp_endpoint("::", port)

    @property
    def listener_dead(self) -> bool:
        """Whether the listener is marked dead, as ``UDP6RPC.listener_dead``."""
        return self._listener_dead

    def listener_snapshot(self) -> Udp6ListenerSnapshot:
        """The listener's health, as ``UDP6RPC.listener_snapshot``; the mock never fails a send."""
        return Udp6ListenerSnapshot(
            bind=self._bind,
            listener_dead=self._listener_dead,
            listener_started_at=None,
            last_registration_received_at=self._last_registration_received_at,
            send_failure_count=0,
        )

    async def restart_listener(self) -> None:
        """Mirror UDP6RPC.restart_listener for the in-memory mock.

        The real method tears down and rebuilds the inner asyncio datagram
        transport, preserving the bind tuple and registered handlers. The
        in-memory mock has no socket to rebuild — but the watchdog in
        ``MeshGateway._udp6_watchdog_loop`` calls ``restart_listener`` on
        whatever wrapper is wired in, so the mock must expose the same
        method or the e2e listener-recovery test AttributeErrors. Clearing
        ``_listener_dead`` is the load-bearing post-condition: the watchdog
        and the diag handler both read that flag.
        """
        log.debug("[MockUDP6] restart_listener (no-op; clearing _listener_dead)")
        self._listener_dead = False

    async def shutdown(self) -> None:
        """Shutdown: unregister this endpoint (registration/advertisement plane).

        Mirror of ``MockCoAPRPC.shutdown`` for UDP so a swapped-out node also
        leaves the multicast listener set and can't re-register after a swap.
        Guarded on a live bus instance.
        """
        bus = InMemoryMeshBus._instance
        if bus is not None:
            bus.unregister_udp(self._bind)
        log.debug("[MockUDP6] Shutdown")


class _MockRequest:
    """Mock aiocoap request for handler compatibility."""

    def __init__(
        self,
        payload: bytes,
        uri: str,
        uri_path: Optional[tuple[str, ...]] = None,
    ) -> None:
        self.payload = payload
        self.remote = _MockRemote(uri)
        self.opt = _MockOpt(uri_path or ())
        self.code = 2  # POST


class _MockRemote:
    """Mock remote address."""

    def __init__(self, uri: str) -> None:
        self.uri = uri


class _MockOpt:
    """Mock request options."""

    def __init__(self, uri_path: tuple[str, ...]) -> None:
        self.uri_path = uri_path


class _MockResponse:
    """Mock aiocoap response."""

    def __init__(self, code: int, payload: bytes) -> None:
        self.code = code
        self.payload = payload
