# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Real-aiocoap test harness for mesh transport tests.

Provides fixtures and a FaultNode that runs a real aiocoap context.
Tests that depend on Linux kernel semantics (dual-stack ::, SO_REUSEPORT)
are marked with the skipif markers below. Local-dev macOS skips them; CI
on Linux runs them.

Running the Linux-gated tests locally on macOS (Docker)::

    # No IPv6 network is needed: tests/conftest.py lets aiocoap resolve
    # ::1 on a host whose only IPv6 address is loopback.
    docker run --rm \\
      --sysctl net.ipv6.conf.all.disable_ipv6=0 \\
      --sysctl net.ipv6.conf.lo.disable_ipv6=0 \\
      -v "<repo-root>":/work \\
      -w /work/<path-to>/gateway/gateway-server \\
      -e UV_PROJECT_ENVIRONMENT=/tmp/uvenv \\
      ghcr.io/astral-sh/uv:python3.11-bookworm \\
      uv run pytest tests/integration/mesh tests/integration/transport -v

(mount the repo root so the ``shared/`` symlinks resolve;
``UV_PROJECT_ENVIRONMENT`` keeps the container's venv off the host's
darwin ``.venv``)

for the full design.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import socket
import sys
from typing import TYPE_CHECKING

import aiocoap
import aiocoap.error
import aiocoap.resource as resource
import pytest
import pytest_asyncio
from aiocoap.numbers.constants import TransportTuning

from src.mesh.coap_rpc import CoAPRPC

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from typing import Optional

requires_linux_dual_stack = pytest.mark.skipif(
    sys.platform == "darwin",
    reason="Linux-only: relies on dual-stack `::` binding semantics; " "Darwin's IPV6_V6ONLY default differs.",
)

requires_linux_so_reuseport = pytest.mark.skipif(
    sys.platform == "darwin",
    reason="Linux-only: SO_REUSEPORT immediate-rebind semantics; " "Darwin requires longer wait for UDP port release.",
)


class FastReliable(TransportTuning):
    """Reliable transport tuning with a tiny retransmit schedule.

    Tests monkeypatch ``aiocoap.Reliable`` to this class (the gateway's real
    client reads it at call-time in ``CoAPRPC.send_rpc``) so a silent server
    exhausts retransmits and raises ``ConRetransmitsExceeded`` in well under a
    second instead of the ~45s default:

    MAX_TRANSMIT_SPAN = ACK_TIMEOUT * (2**MAX_RETRANSMIT - 1) * ACK_RANDOM_FACTOR
                      = 0.1 * (2**2 - 1) * 1.0 = 0.3s

    MAX_LATENCY is also shrunk so EXCHANGE_LIFETIME
    (= MAX_TRANSMIT_SPAN + 2*MAX_LATENCY + ACK_TIMEOUT) collapses to ~1.4s
    rather than the stock ~200s — if a request ever lands on a still-up server
    (empty-ACK then silence), a no-timeout await fails in ~1.4s instead of
    hanging the suite.
    """

    ACK_TIMEOUT = 0.1
    ACK_RANDOM_FACTOR = 1.0
    MAX_RETRANSMIT = 2
    MAX_LATENCY = 0.5


# aiocoap's optional WebSocket server transport (always loaded with the
# default server-context configuration) computes its bind port as
# ``port + 3000`` (see ``aiocoap.transports.ws``). If the bind port is
# above this threshold, that arithmetic overflows the 16-bit port range
# and ``socket.bind()`` raises ``OverflowError: port must be 0-65535``.
# macOS's default ephemeral port range (49152-65535) frequently lands
# allocations in the affected zone; Linux's default range (32768-60999)
# does not. We constrain ``free_port`` to keep the WS transport's
# offset port in range so the harness behaves consistently on both.
_MAX_AIOCOAP_SAFE_PORT = 65535 - 3000


@pytest.fixture
def free_port() -> int:
    """Pick a free IPv6 port on ::1 for the duration of a test.

    Binds, reads getsockname, closes. The port may race with another
    process binding it before the test reuses it; a test that binds it
    itself must then retry on a new port, as :func:`start_fault_node` does.

    The port is constrained to be aiocoap-WS-safe (see
    ``_MAX_AIOCOAP_SAFE_PORT`` above). On macOS this matters because the
    OS allocates ephemeral ports in 49152-65535 and a port over 62535
    would overflow aiocoap's WS transport ``port + 3000`` arithmetic.
    """
    return pick_free_port()


def pick_free_port() -> int:
    """A free, aiocoap-WS-safe port on ::1 (see :func:`free_port`)."""
    for _ in range(50):
        s = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        try:
            s.bind(("::1", 0))
            port = s.getsockname()[1]
        finally:
            s.close()
        if port <= _MAX_AIOCOAP_SAFE_PORT:
            return port
    raise RuntimeError(
        f"Could not allocate a free port at or below {_MAX_AIOCOAP_SAFE_PORT} "
        "after 50 attempts; ephemeral port range may be saturated."
    )


@pytest_asyncio.fixture
async def coap_rpc_server(free_port: int) -> AsyncIterator[CoAPRPC]:
    """Real CoAPRPC server bound to ::1 on a free port.

    Lifecycle: start fresh per test, shutdown after.
    """
    rpc = await CoAPRPC.create_server(bind=("::1", free_port))
    try:
        yield rpc
    finally:
        await rpc.shutdown()


@pytest_asyncio.fixture
async def coap_rpc_server_dualstack(free_port: int) -> AsyncIterator[CoAPRPC]:
    """Real CoAPRPC server bound to dual-stack `::` on a free port.

    Linux-only because Darwin's IPV6_V6ONLY default differs. Tests
    using this fixture should add `@requires_linux_dual_stack`.
    """
    rpc = await CoAPRPC.create_server(bind=("::", free_port))
    try:
        yield rpc
    finally:
        await rpc.shutdown()


@pytest_asyncio.fixture
async def coap_rpc_client() -> AsyncIterator[CoAPRPC]:
    """Real CoAPRPC client context (no server site)."""
    rpc = await CoAPRPC.create_client()
    try:
        yield rpc
    finally:
        await rpc.shutdown()


class _SilentDropProtocol(asyncio.DatagramProtocol):
    """A UDP listener that receives datagrams and never replies.

    Used by ``FaultNode.configure_respond_once_then_hang``: after the first
    real response, the FaultNode swaps its aiocoap server for one of these on
    the same port. Because nothing ever ACKs the client's confirmable (CON)
    request at the message layer, the client's retransmit machinery exhausts
    and raises a real ``aiocoap.error.ConRetransmitsExceeded``. (A *hung
    handler* cannot reproduce this: aiocoap's server ACKs the CON before the
    resource handler runs, so the client would see an empty-ACK + silence and
    eventually a ``RequestTimedOut`` at EXCHANGE_LIFETIME, never a retransmit
    timeout.)
    """

    def datagram_received(self, data: bytes, addr: object) -> None:  # noqa: ARG002
        # Intentionally drop every datagram — never reply.
        return


class FaultNode:
    """A real aiocoap CoAP node that can be programmed to inject failures.

    All requests reach a single `_FaultResource` registered at /rpc; the
    behavior is configured by calling configure_*() before the client
    fires. State is reset on each call to a configure method.
    """

    def __init__(self, context: Optional[aiocoap.Context], port: int) -> None:
        self._context = context
        self._port = port
        self._behavior: str = "respond_204"  # default: empty 2.04 CHANGED
        self._payload: bytes = b""
        self._response_code: aiocoap.Code = aiocoap.CHANGED
        self._delay: float = 0.0
        self._raise_exc: Optional[Exception] = None
        self._has_responded: bool = False  # latch for respond_once_then_hang
        # Set when respond_once_then_hang swaps the aiocoap server for a
        # silent-drop UDP listener on the same port (see that method).
        self._silent_transport: Optional[asyncio.BaseTransport] = None
        self._go_silent_task: Optional[asyncio.Task[None]] = None
        # Deterministic control surface (no sleep-based races):
        self._silent_event = asyncio.Event()  # set once go_silent's swap is live
        self._release_event = asyncio.Event()  # respond_on_signal: gates parked handlers
        self._blocked_event = asyncio.Event()  # respond_on_signal: a request is parked
        self._signal_handler_entries = 0  # respond_on_signal: handler entry count

    @property
    def uri(self) -> str:
        return f"coap://[::1]:{self._port}"

    def configure_respond_with(self, code: aiocoap.Code, payload: bytes = b"") -> None:
        """Next request: respond with given code and payload."""
        self._behavior = "respond_with"
        self._response_code = code
        self._payload = payload

    def configure_respond_with_delay(self, seconds: float, then_code: aiocoap.Code = aiocoap.CONTENT) -> None:
        self._behavior = "delay"
        self._delay = seconds
        self._response_code = then_code

    def configure_hang_forever(self) -> None:
        self._behavior = "hang"

    def configure_respond_once_then_hang(self) -> None:
        """Respond normally to the first request, then go silent on the wire.

        Reproduces the production 'node answers once, then goes silent' shape
        that the ConRetransmitsExceeded errors hit: the first request to /rpc
        gets a real 2.04 CHANGED response, then the FaultNode shuts down its
        aiocoap server and binds a :class:`_SilentDropProtocol` listener on the
        same port. Every subsequent confirmable (CON) request therefore reaches
        a socket that never ACKs at the message layer, so the client's
        retransmit machinery exhausts and raises a real
        ``aiocoap.error.ConRetransmitsExceeded``.

        Why not hang the handler? aiocoap's server ACKs the incoming CON at the
        message layer *before* the resource handler runs, so an
        ``asyncio.Event().wait()`` inside the handler yields an empty-ACK +
        no-response (a ``RequestTimedOut`` at EXCHANGE_LIFETIME), never a
        retransmit timeout. Message-layer silence is the only way to provoke
        ``ConRetransmitsExceeded`` from a real client. The 'responded' latch is
        reset here so the mode is repeatable within a single FaultNode instance.
        """
        self._behavior = "respond_once_then_hang"
        self._has_responded = False
        self._silent_event.clear()

    async def _start_server(self) -> None:
        """(Re)create this node's aiocoap server context on its port.

        Wires a fresh :class:`_FaultResource` at /rpc and stores the context on
        ``self._context``. Used for initial startup (by the ``fault_node`` /
        ``fault_node_factory`` fixtures) and by :meth:`resume` to bring a
        silenced node back — the same same-port rebuild
        ``CoAPRPC.restart_context`` performs in production.
        """
        site = resource.Site()
        self._context = await aiocoap.Context.create_server_context(site=None, bind=("::1", self._port))
        site.add_resource(["rpc"], _FaultResource(self))
        self._context.serversite = site

    async def go_silent(self, *, drain_delay: float = 0.0) -> None:
        """Establish message-layer silence on the port, deterministically.

        Shuts the aiocoap server and binds a :class:`_SilentDropProtocol` on the
        same port, so every later confirmable (CON) request retransmit-exhausts
        into a real ``aiocoap.error.ConRetransmitsExceeded``. Awaitable end to
        end — when this returns (and ``_silent_event`` is set), silence is live;
        callers use :meth:`wait_until_silent` instead of awaiting a private
        task. Idempotent: a second call while already silent is a no-op.

        ``drain_delay`` lets an in-flight response leave the server before its
        context is torn down (``respond_once_then_hang`` schedules this with a
        small delay); explicit callers between polls pass 0.
        """
        if self._silent_transport is not None:
            return  # already silent
        if drain_delay:
            await asyncio.sleep(drain_delay)
        if self._context is not None:
            with contextlib.suppress(Exception):
                await self._context.shutdown()
            self._context = None
        loop = asyncio.get_running_loop()
        transport, _ = await loop.create_datagram_endpoint(
            _SilentDropProtocol,
            local_addr=("::1", self._port),
        )
        self._silent_transport = transport
        self._silent_event.set()

    async def wait_until_silent(self, timeout: float = 5.0) -> None:
        """Resolve once :meth:`go_silent` has bound the silent-drop socket.

        Raises AssertionError (not a bare hang) if silence never establishes —
        e.g. the test forgot to trigger the behavior that schedules the swap.
        """
        try:
            async with asyncio.timeout(timeout):
                await self._silent_event.wait()
        except TimeoutError as err:
            raise AssertionError(f"FaultNode on port {self._port} never went silent within {timeout}s") from err

    async def resume(self) -> None:
        """Reverse :meth:`go_silent`: drop the silent socket, rebind a live server.

        Closes the silent-drop listener and re-creates the aiocoap server on the
        same port via :meth:`_start_server`, so a node can go unreachable and
        then reachable again across a gateway context reset (the fleet-recovery
        shape). Relies on prompt same-port UDP rebind semantics — tests using it
        carry ``requires_linux_so_reuseport``. No-op if the node is already live.
        """
        if self._context is not None:
            return  # already live
        if self._silent_transport is not None:
            self._silent_transport.close()
            self._silent_transport = None
        self._silent_event.clear()
        # Let the closed datagram socket release the port before re-binding.
        await asyncio.sleep(0.1)
        await self._start_server()

    def configure_respond_on_signal(self) -> None:
        """Park every request in the handler until :meth:`release` is called.

        Deterministic alternative to delay/hang for concurrency tests: each
        request entering the handler bumps :attr:`signal_handler_entries` and
        sets the blocked event (so a test can ``await wait_until_blocked()``),
        then waits for :meth:`release`. Lets a test hold one exchange open and
        observe whether a second request to the same peer can overlap it
        (NSTART=1) without any sleeps.
        """
        self._behavior = "respond_on_signal"
        self._release_event.clear()
        self._blocked_event.clear()
        self._signal_handler_entries = 0

    def release(self) -> None:
        """Release every request currently parked in the signal handler."""
        self._release_event.set()

    def withhold(self) -> None:
        """Re-arm after :meth:`release`: later requests park again."""
        self._release_event.clear()

    async def wait_until_blocked(self, timeout: float = 5.0) -> None:
        """Resolve once at least one request is parked in the signal handler.

        Level-triggered (stays set after the first park) — to count subsequent
        arrivals use :attr:`signal_handler_entries`. Raises AssertionError if no
        request arrives within ``timeout``.
        """
        try:
            async with asyncio.timeout(timeout):
                await self._blocked_event.wait()
        except TimeoutError as err:
            raise AssertionError(f"no request reached FaultNode on port {self._port} within {timeout}s") from err

    @property
    def signal_handler_entries(self) -> int:
        """Requests that have entered the respond_on_signal handler so far."""
        return self._signal_handler_entries

    def configure_raise_during_handler(self, exc: Exception) -> None:
        self._behavior = "raise"
        self._raise_exc = exc

    async def shutdown_context_mid_request(self) -> None:
        """Schedule a context shutdown that fires once a request arrives.

        Producing a real LibraryShutdown propagated through aiocoap's
        token manager rather than synthesizing it.
        """
        self._behavior = "shutdown_during"

    async def simulate_econnrefused(self) -> None:
        """Bind a socket to a port, immediately close it, leaving the
        port refusing new datagrams. The kernel returns ICMPv6 Port
        Unreachable; aiocoap wraps the resulting OSError(ECONNREFUSED)
        in NetworkError. This is the realistic ECONNREFUSED path."""
        assert self._context is not None
        await self._context.shutdown()
        self._context = None  # mark as dead; uri still points at the closed port

    async def _handle(self, request: aiocoap.Message) -> aiocoap.Message:  # noqa: ARG002
        if self._behavior == "respond_with":
            return aiocoap.Message(code=self._response_code, payload=self._payload)
        if self._behavior == "delay":
            await asyncio.sleep(self._delay)
            return aiocoap.Message(code=self._response_code)
        if self._behavior == "hang":
            await asyncio.Event().wait()  # never resolves
        if self._behavior == "raise":
            assert self._raise_exc is not None
            raise self._raise_exc
        if self._behavior == "shutdown_during":
            assert self._context is not None
            # Store a strong reference so the task isn't garbage-collected
            # mid-flight (RUF006); aiocoap's shutdown is what we're racing.
            self._shutdown_task = asyncio.create_task(self._context.shutdown())
            await asyncio.sleep(0.05)  # give shutdown time to start
            return aiocoap.Message(code=aiocoap.CHANGED)
        if self._behavior == "respond_once_then_hang":
            # First request: answer normally, then schedule the swap to a
            # silent-drop listener so every later request retransmit-exhausts.
            # (Keep a strong reference to the task per RUF006.)
            if not self._has_responded:
                self._has_responded = True
                self._go_silent_task = asyncio.create_task(self.go_silent(drain_delay=0.05))
                return aiocoap.Message(code=aiocoap.CHANGED)
            # If a request still reaches the handler before the swap completes,
            # park it; the silent listener will own the port momentarily after.
            await asyncio.Event().wait()  # pragma: no cover -- swap normally wins the race
        if self._behavior == "respond_on_signal":
            # Park until the test calls release(); see configure_respond_on_signal.
            self._signal_handler_entries += 1
            self._blocked_event.set()
            await self._release_event.wait()
            return aiocoap.Message(code=aiocoap.CHANGED)
        return aiocoap.Message(code=aiocoap.CHANGED)


class _FaultResource(resource.Resource):
    """Internal aiocoap resource that delegates to a FaultNode."""

    def __init__(self, node: FaultNode) -> None:
        super().__init__()
        self._node = node

    async def render_post(self, request: aiocoap.Message) -> aiocoap.Message:
        return await self._node._handle(request)

    async def render_get(self, request: aiocoap.Message) -> aiocoap.Message:
        return await self._node._handle(request)


_START_ATTEMPTS = 5


async def start_fault_node(port: int) -> FaultNode:
    """A started FaultNode on *port*, or on a new free port if *port* was taken.

    A free port is only free when it was probed: between that and the bind,
    another process (another test job on the same host) can take it. The bind
    then fails with EADDRINUSE, and a new port is as good as the old one.
    """
    for _ in range(_START_ATTEMPTS - 1):
        node = FaultNode(None, port)
        try:
            await node._start_server()
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
            port = pick_free_port()
            continue
        return node
    node = FaultNode(None, port)
    await node._start_server()
    return node


@pytest_asyncio.fixture
async def fault_node(free_port: int) -> AsyncIterator[FaultNode]:
    """A real aiocoap CoAP server registered at /rpc with FaultNode behavior."""
    node = await start_fault_node(free_port)
    try:
        yield node
    finally:
        # Drain any in-flight respond_once_then_hang swap so it doesn't bind a
        # silent listener (or touch the context) after teardown begins.
        if node._go_silent_task is not None:
            with contextlib.suppress(Exception):
                await node._go_silent_task
        if node._context is not None:
            with contextlib.suppress(Exception):
                await node._context.shutdown()
        # Close the silent-drop listener that respond_once_then_hang may have
        # bound on the port in place of the aiocoap server.
        if node._silent_transport is not None:
            with contextlib.suppress(Exception):
                node._silent_transport.close()


@pytest_asyncio.fixture
async def fault_node_factory():
    """Returns an async factory for creating multiple FaultNodes per test.

    Each call yields a fresh FaultNode bound to a new free port. All
    are torn down together at fixture exit.
    """
    nodes: list[FaultNode] = []

    async def _make() -> FaultNode:
        node = await start_fault_node(pick_free_port())
        nodes.append(node)
        return node

    yield _make

    for node in nodes:
        # Mirror the single-node `fault_node` teardown: drain any in-flight
        # respond_once_then_hang swap so it doesn't bind a silent listener (or
        # touch the context) after teardown begins, shut the context, then
        # close the silent-drop listener the swap may have bound on the port.
        if node._go_silent_task is not None:
            with contextlib.suppress(Exception):
                await node._go_silent_task
        if node._context is not None:
            with contextlib.suppress(Exception):
                await node._context.shutdown()
        if node._silent_transport is not None:
            with contextlib.suppress(Exception):
                node._silent_transport.close()


async def assert_nstart_freed(client: CoAPRPC, target_uri: str, timeout: float = 2.0) -> None:
    """Functional assertion: the NSTART=1 slot for `target_uri` is free.

    Fires a fresh request to the target. If a previous request leaked
    its NSTART slot, the new request queues behind it and never
    completes within `timeout`. We accept any response (success OR
    error) — what we're testing is that aiocoap accepts and progresses
    the request, not the response code.
    """
    try:
        async with asyncio.timeout(timeout):
            await client.send_rpc(target_uri, "ping", [])
    except aiocoap.error.NetworkError:
        pass  # any network error is fine — slot was free enough to try
    except TimeoutError as err:
        raise AssertionError(
            f"NSTART slot for {target_uri} appears stuck: " f"new request did not progress within {timeout}s"
        ) from err


@pytest.fixture
def advance_clock(monkeypatch: pytest.MonkeyPatch):
    """Monkey-patch src.core.shared.clock.epoch and time.monotonic so
    tests can simulate the passage of time. Returns a callable that
    advances both clocks by N seconds.
    """
    import time as _time

    from src.core.shared import clock

    state = {"epoch_offset": 0.0, "monotonic_offset": 0.0}
    real_epoch = clock.epoch
    real_monotonic = _time.monotonic

    def patched_epoch() -> float:
        return real_epoch() + state["epoch_offset"]

    def patched_monotonic() -> float:
        return real_monotonic() + state["monotonic_offset"]

    monkeypatch.setattr(clock, "epoch", patched_epoch)
    monkeypatch.setattr(_time, "monotonic", patched_monotonic)

    def advance(seconds: float) -> None:
        state["epoch_offset"] += seconds
        state["monotonic_offset"] += seconds

    return advance
