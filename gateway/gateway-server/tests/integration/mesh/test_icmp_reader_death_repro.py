# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The ICMPv6 reader death: a real-kernel reproduction and its regression test.

A whole fleet can go dark at once: a single ICMPv6 port-unreachable from one
rebooting node silences the gateway's CoAP reader until the recvq watchdog
throws away the whole CoAP context. The mechanism, pinned here:

* aiocoap's udp6 transport sets ``IPV6_RECVERR`` so ICMP errors are reported on
  the socket's error queue. A side effect is that the socket then raises
  ``POLLERR`` on epoll.
* libuv's ``uv__poll_io`` treats ``POLLERR`` as fatal for the watcher: it calls
  ``uv__io_stop()`` + ``uv__handle_stop()`` and reports ``UV_EBADF``. The fd is
  never polled again.
* uvicorn selects uvloop whenever it is importable, and ``uvicorn[standard]``
  installs it — so the gateway image runs libuv, while pytest runs the asyncio
  selector loop, which simply keeps reporting readability. That divergence is
  why a test on the asyncio loop alone stays green while the gateway goes deaf.

The socket stays open the whole time, which is why the failure is so quiet: the
poll loop keeps sending, the receive queue climbs (tens of KB) and
holds, and every peer on the shared socket goes deaf at once.

Four groups of tests, in widening scope:

1. **The mechanism**, with no aiocoap at all — one socket, one ``add_reader``:
   the defect under uvloop, the asyncio control that shows why asyncio-only
   tests miss it, and the isolated re-arm that fixes it.
2. **The fleet-visible consequence** at the aiocoap level: unpatched, one
   peer's ICMP error silences every other peer; patched, only the peer that
   actually went away is affected. The unpatched case restores genuine
   upstream callables from ``_ORIGINALS`` rather than simulating them.
3. **The soak**: 150 consecutive ICMP errors, and a bound on transport residue
   across repeated context rebuilds.
4. **The fix's own failure modes**: registration in a clean
   ``contextvars.Context`` (registering in the caller's context is a bug)
   and re-arming being a no-op on a closed transport.

Everything that needs the kernel is Linux-only — ``MSG_ERRQUEUE`` and
``IPV6_RECVERR`` are what the bug is made of, and Darwin has neither. Run those
on macOS with the Docker recipe in ``src/testing/coap_test_harness.py``'s
module docstring. The last two run anywhere; they exercise our own code.
"""

from __future__ import annotations

import asyncio
import contextlib
import socket
import sys
import weakref
from typing import TYPE_CHECKING, Any

import pytest
from aiocoap.util import socknumbers

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine

pytestmark = pytest.mark.integration

requires_recverr = pytest.mark.skipif(
    sys.platform == "darwin" or not socknumbers.HAS_RECVERR,
    reason="Linux-only: the defect is IPV6_RECVERR/MSG_ERRQUEUE meeting the event loop's poller.",
)

uvloop = pytest.importorskip("uvloop", reason="uvloop is the production event loop; the defect needs libuv.")


def run_on(loop_kind: str, coro: Coroutine[Any, Any, Any]) -> Any:
    """Run one coroutine on a named event loop.

    These tests own a loop each rather than taking pytest-asyncio's, because
    *which* loop runs the code is the variable under test.
    """
    if loop_kind == "uvloop":
        return uvloop.run(coro)
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Loop level: the mechanism itself, with no CoAP in the picture
# ---------------------------------------------------------------------------


async def _icmp_scenario(*, rearm: bool) -> dict[str, int]:  # noqa: C901
    """Send to a live peer and a dead port; report how much the reader saw.

    Models the gateway's socket exactly: one IPv6 UDP socket with
    ``IPV6_RECVERR``, watched by ``loop.add_reader``, talking to several peers
    at once. The "dead port" is a bound-then-closed socket, so the kernel
    generates a genuine ICMPv6 port-unreachable — the same delivery path as a
    node whose IPv6 stack is up but whose CoAP port is not yet bound.
    """
    loop = asyncio.get_running_loop()
    counters = {"reads": 0, "errq": 0, "reads_after_icmp": 0}
    icmp_seen = False

    me = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    me.setblocking(False)
    me.bind(("::1", 0))
    me.setsockopt(socket.IPPROTO_IPV6, socknumbers.IPV6_RECVERR, 1)

    peer = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    peer.setblocking(False)
    peer.bind(("::1", 0))
    peer_port = peer.getsockname()[1]

    dead = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    dead.bind(("::1", 0))
    dead_port = dead.getsockname()[1]
    dead.close()

    def reader() -> None:
        nonlocal icmp_seen
        try:
            me.recvmsg(4096, 1024, socknumbers.MSG_ERRQUEUE)
        except OSError:
            pass
        else:
            counters["errq"] += 1
            icmp_seen = True
            if rearm:
                # The fix under test, in its smallest form.
                loop.remove_reader(me.fileno())
                loop.add_reader(me.fileno(), reader)
        try:
            me.recvmsg(4096, 1024)
        except OSError:
            pass
        else:
            counters["reads"] += 1
            if icmp_seen:
                counters["reads_after_icmp"] += 1

    def echo() -> None:
        try:
            data, addr = peer.recvfrom(4096)
        except OSError:
            return
        peer.sendto(b"R" * 200, addr)

    loop.add_reader(me.fileno(), reader)
    loop.add_reader(peer.fileno(), echo)

    async def traffic(n: int, *, poison: bool) -> None:
        for _ in range(n):
            for port in (peer_port, dead_port) if poison else (peer_port,):
                # A still-pending sk_err surfaces on the next send. Not the
                # thing under test; the reader counters are.
                with contextlib.suppress(OSError):
                    me.sendto(b"ping", ("::1", port))
            await asyncio.sleep(0.005)
        await asyncio.sleep(0.2)

    try:
        await traffic(20, poison=False)
        assert counters["reads"] == 20, "the reader must be healthy before the ICMP"
        await traffic(5, poison=True)
        await traffic(20, poison=False)
    finally:
        for s in (me, peer):
            loop.remove_reader(s.fileno())
            s.close()
    return counters


@requires_recverr
def test_icmp_kills_the_reader_under_uvloop() -> None:
    """The defect, stated as a fact about the production event loop.

    If this ever starts passing 25/25, libuv or uvloop changed their POLLERR
    handling and the ``icmp_reader_stall`` patch can be retired — see its
    removal condition in ``src/mesh/_aiocoap_patches.py``.
    """
    counters = run_on("uvloop", _icmp_scenario(rearm=False))

    assert counters["errq"] >= 1, "the ICMPv6 error never reached the error queue"
    assert counters["reads_after_icmp"] < 5, (
        "expected the reader to go deaf after one ICMPv6 port-unreachable, but it "
        f"delivered {counters['reads_after_icmp']} of 25 later datagrams"
    )


@requires_recverr
def test_icmp_does_not_kill_the_reader_under_asyncio() -> None:
    """The control: same kernel, same socket options, level-triggered poller.

    This is the half of the pair that explains why asyncio-only tests stay green.
    """
    counters = run_on("asyncio", _icmp_scenario(rearm=False))

    assert counters["errq"] >= 1
    assert counters["reads_after_icmp"] >= 20, (
        "asyncio's selector loop should keep draining after an ICMP error; got " f"{counters['reads_after_icmp']} of 25"
    )


@requires_recverr
def test_rearming_the_reader_restores_delivery_under_uvloop() -> None:
    """The fix, isolated: re-register the reader once an ICMP error is read."""
    counters = run_on("uvloop", _icmp_scenario(rearm=True))

    assert counters["errq"] >= 1
    assert (
        counters["reads_after_icmp"] >= 20
    ), f"re-arming should restore delivery; got {counters['reads_after_icmp']} of 25"


# ---------------------------------------------------------------------------
# aiocoap level: the fleet-visible consequence, and the shipped patch
# ---------------------------------------------------------------------------


async def _coap_scenario(*, patched: bool) -> dict[str, Any]:
    """Three CoAP peers on loopback; kill one mid-load, then poll the others.

    This is the local form of the fleet-wide reader death and of an
    ``ip6tables REJECT`` injection that reproduces it: the gateway holds one shared
    client socket for the whole fleet, so an error attributed to one peer is
    delivered on the socket every other peer depends on.
    """
    import aiocoap
    import aiocoap.resource as resource
    from aiocoap.numbers.constants import TransportTuning

    from src.mesh import _aiocoap_patches

    class Fast(TransportTuning):
        ACK_TIMEOUT = 0.2
        ACK_RANDOM_FACTOR = 1.0
        MAX_RETRANSMIT = 2
        MAX_LATENCY = 0.5

    class Echo(resource.Resource):
        async def render_get(self, request: Any) -> Any:
            return aiocoap.Message(payload=b"ok" * 64, code=aiocoap.CONTENT)

    _aiocoap_patches.apply()
    restore: list[tuple[str, Callable[..., Any]]] = []
    if not patched:
        # Put genuine upstream behavior back for the length of this scenario, so
        # the "unpatched" case is really upstream and not a mock of it.
        from aiocoap.transports.udp6 import MessageInterfaceUDP6

        for attr, key in (
            ("datagram_errqueue_received", "icmp_reader_stall.errqueue"),
            ("error_received", "icmp_reader_stall.error_received"),
        ):
            restore.append((attr, getattr(MessageInterfaceUDP6, attr)))
            setattr(MessageInterfaceUDP6, attr, _aiocoap_patches._ORIGINALS[key])

    ports: list[int] = []
    servers: list[Any] = []
    client = None
    try:
        for _ in range(3):
            site = resource.Site()
            site.add_resource(["r"], Echo())
            probe = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
            probe.bind(("::1", 0))
            port = probe.getsockname()[1]
            probe.close()
            servers.append(await aiocoap.Context.create_server_context(site, bind=("::1", port)))
            ports.append(port)

        client = await aiocoap.Context.create_client_context()

        async def hit(port: int) -> bool:
            msg = aiocoap.Message(code=aiocoap.GET, uri=f"coap://[::1]:{port}/r", transport_tuning=Fast)
            try:
                resp = await asyncio.wait_for(client.request(msg, handle_blockwise=False).response, timeout=3)
            except Exception:  # noqa: BLE001
                return False
            return bool(resp.code.is_successful())

        async def load(rounds: int, targets: list[int], inflight: int = 6) -> int:
            ok = 0
            for _ in range(rounds):
                results = await asyncio.gather(*[hit(p) for p in targets for _ in range(inflight)])
                ok += sum(results)
            return ok

        baseline = await load(2, ports)
        survivors = ports[1:]
        await servers[0].shutdown()
        servers[0] = None
        await asyncio.sleep(0.2)

        # The victim's datagrams draw ICMPv6 port-unreachable onto the shared socket.
        await load(4, ports)
        # The discriminator: peers that were never touched.
        survived = await load(3, survivors)
        return {
            "baseline_ok": baseline,
            "baseline_expected": len(ports) * 2 * 6,
            "survivor_ok": survived,
            "survivor_expected": len(survivors) * 3 * 6,
        }
    finally:
        for ctx in [*servers, client]:
            if ctx is not None:
                with contextlib.suppress(Exception):
                    await ctx.shutdown()
        for attr, original in restore:
            from aiocoap.transports.udp6 import MessageInterfaceUDP6

            setattr(MessageInterfaceUDP6, attr, original)


@requires_recverr
def test_unpatched_aiocoap_goes_fleet_deaf_after_one_peer_icmp() -> None:
    """One peer's ICMPv6 error silences every other peer on the shared socket."""
    result = run_on("uvloop", _coap_scenario(patched=False))

    assert result["baseline_ok"] == result["baseline_expected"], "the fleet was not healthy to begin with"
    assert result["survivor_ok"] == 0, (
        "expected total fleet deafness on unpatched aiocoap under uvloop; "
        f"{result['survivor_ok']}/{result['survivor_expected']} survivor requests answered"
    )


@requires_recverr
def test_patched_aiocoap_keeps_serving_the_rest_of_the_fleet() -> None:
    """With the re-arm patch, only the peer that actually went away is affected."""
    result = run_on("uvloop", _coap_scenario(patched=True))

    assert result["baseline_ok"] == result["baseline_expected"], "the fleet was not healthy to begin with"
    assert result["survivor_ok"] == result["survivor_expected"], (
        "untouched peers must keep answering after one peer's ICMPv6 error; got "
        f"{result['survivor_ok']}/{result['survivor_expected']}"
    )


# ---------------------------------------------------------------------------
# Soak: the fix must not trade the wedge for a leak
# ---------------------------------------------------------------------------


async def _soak_scenario(*, rounds: int, icmp_events: int, patched: bool) -> dict[str, Any]:
    """Build and tear down several contexts under ICMP load, counting transports.

    The re-arm builds a fresh closure and registers it with the loop on every
    error-queue delivery. The obvious way to get that wrong is to capture the
    transport strongly, which would keep every transport alive across the
    watchdog's context rebuilds — turning a bounded outage into a slow leak,
    which is the worse failure because it goes unnoticed.

    The measurement is comparative on purpose. aiocoap keeps a couple of closed
    transport objects reachable after ``shutdown()`` on its own — their sockets
    are released (``__sock is None``), so that is object residue rather than a
    file-descriptor leak — and an absolute "must be zero" assertion would be
    measuring upstream's housekeeping instead of ours.
    """
    import gc

    import aiocoap
    import aiocoap.resource as resource
    from aiocoap.numbers.constants import TransportTuning
    from aiocoap.util.asyncio.recvmsg import RecvmsgSelectorDatagramTransport

    from src.mesh import _aiocoap_patches

    class Fast(TransportTuning):
        ACK_TIMEOUT = 0.2
        ACK_RANDOM_FACTOR = 1.0
        MAX_RETRANSMIT = 1
        MAX_LATENCY = 0.3

    class Echo(resource.Resource):
        async def render_get(self, request: Any) -> Any:
            return aiocoap.Message(payload=b"ok", code=aiocoap.CONTENT)

    _aiocoap_patches.apply()
    restore: list[tuple[str, Any]] = []
    if not patched:
        from aiocoap.transports.udp6 import MessageInterfaceUDP6

        for attr, key in (
            ("datagram_errqueue_received", "icmp_reader_stall.errqueue"),
            ("error_received", "icmp_reader_stall.error_received"),
        ):
            restore.append((attr, getattr(MessageInterfaceUDP6, attr)))
            setattr(MessageInterfaceUDP6, attr, _aiocoap_patches._ORIGINALS[key])

    live: Any = weakref.WeakSet()
    original_init = RecvmsgSelectorDatagramTransport.__init__

    def tracking_init(self: Any, loop: Any, sock: Any, protocol: Any, waiter: Any) -> None:
        original_init(self, loop, sock, protocol, waiter)
        live.add(self)

    RecvmsgSelectorDatagramTransport.__init__ = tracking_init  # type: ignore[method-assign]
    try:
        site = resource.Site()
        site.add_resource(["r"], Echo())
        probe = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        probe.bind(("::1", 0))
        good_port = probe.getsockname()[1]
        probe.close()
        server = await aiocoap.Context.create_server_context(site, bind=("::1", good_port))

        probe = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        probe.bind(("::1", 0))
        dead_port = probe.getsockname()[1]
        probe.close()  # nothing listens here: every send draws an ICMPv6 error

        async def hit(ctx: Any, port: int) -> bool:
            msg = aiocoap.Message(code=aiocoap.GET, uri=f"coap://[::1]:{port}/r", transport_tuning=Fast)
            try:
                resp = await asyncio.wait_for(ctx.request(msg, handle_blockwise=False).response, timeout=2)
            except Exception:  # noqa: BLE001
                return False
            return bool(resp.code.is_successful())

        delivered = 0
        attempts = 0
        for _ in range(rounds):
            client = await aiocoap.Context.create_client_context()
            for _ in range(icmp_events):
                await asyncio.gather(hit(client, dead_port), return_exceptions=True)
                attempts += 1
                delivered += int(await hit(client, good_port))
            await client.shutdown()
            await asyncio.sleep(0.05)

        await server.shutdown()
        await asyncio.sleep(0.1)
        gc.collect()
        gc.collect()
        residue = list(live)
        return {
            "delivered": delivered,
            "attempts": attempts,
            "rounds": rounds,
            "live_transports": len(residue),
            "with_open_socket": sum(
                1 for t in residue if getattr(t, "_RecvmsgSelectorDatagramTransport__sock", None) is not None
            ),
        }
    finally:
        RecvmsgSelectorDatagramTransport.__init__ = original_init  # type: ignore[method-assign]
        for attr, original in restore:
            from aiocoap.transports.udp6 import MessageInterfaceUDP6

            setattr(MessageInterfaceUDP6, attr, original)


@requires_recverr
def test_repeated_icmp_errors_do_not_wedge_the_reader() -> None:
    """Sustained ICMP load: the healthy peer answers through every one of them.

    The single-event tests above prove the mechanism; this one is the soak that
    says the re-arm keeps working when it happens 150 times, which is what a
    flapping node actually does.
    """
    result = run_on("uvloop", _soak_scenario(rounds=1, icmp_events=150, patched=True))

    assert (
        result["delivered"] == result["attempts"]
    ), f"the healthy peer must answer through every ICMP error; got {result['delivered']}/{result['attempts']}"


@requires_recverr
def test_rearmed_transports_do_not_outlive_their_contexts() -> None:
    """Repeated context rebuilds must not accumulate transports.

    The risk in a re-arm is trading the wedge for a leak — a re-arm that
    captures the transport strongly would pin every one of them across the
    watchdog's rebuilds. Note what this can and cannot see: a strong
    capture in the callback is in fact *not* reachable, because ``close()``
    calls ``remove_reader``, which drops the loop's reference to the callback
    and with it the only path to the transport: with ``_rearm_reader`` holding
    a strong reference the numbers below do not move.

    So this is a bound, not a trap: whatever residue upstream keeps must not
    scale with the number of rebuilds, and none of it may still hold a socket.
    """
    rounds = 6
    result = run_on("uvloop", _soak_scenario(rounds=rounds, icmp_events=10, patched=True))
    baseline = run_on("uvloop", _soak_scenario(rounds=rounds, icmp_events=10, patched=False))

    assert result["delivered"] == result["attempts"]
    assert result["live_transports"] <= baseline["live_transports"], (
        f"the re-arm retains more transports than upstream does ({result['live_transports']} vs "
        f"{baseline['live_transports']} after {rounds} context rebuilds)"
    )
    assert result["live_transports"] < rounds, (
        f"{result['live_transports']} transports survived {rounds} context rebuilds; residue that "
        "scales with rebuild count is a leak, not upstream's fixed overhead"
    )
    assert result["with_open_socket"] == 0, (
        f"{result['with_open_socket']} residual transports still hold an open socket — close() did "
        "not run, so this is a file-descriptor leak rather than object residue"
    )


def test_rearm_registers_the_reader_in_a_clean_context() -> None:
    """The re-armed reader must not inherit the caller's ContextVars.

    ``add_reader`` snapshots the calling context and replays
    it on every later callback, and one of the two re-arm sites
    (``error_received``) runs inside ``MessageInterfaceUDP6.send``, where
    ``_remote_being_sent_to`` is set for the duration of the send. Registering
    from there makes every subsequent *read* believe a send is in progress; the
    next inbound message that drains aiocoap's backlog re-enters ``send`` and
    trips its own reentrancy assertion.

    Production runs ``python -O``, which strips that assertion — so on a
    gateway the symptom would not be a crash but silent misattribution of
    errors to a stale remote. Hence a test rather than a comment.
    """
    import contextvars

    from src.mesh._aiocoap_patches import _rearm_reader

    marker: contextvars.ContextVar[str | None] = contextvars.ContextVar("marker", default=None)
    seen: list[str | None] = []

    class FakeTransport:
        """The three attributes _rearm_reader touches, and a recording read."""

        def __init__(self, loop: Any, sock: Any) -> None:
            self._loop = loop
            self._RecvmsgSelectorDatagramTransport__sock = sock
            self._RecvmsgSelectorDatagramTransport__sock_fileno = sock.fileno()

        def _read_ready(self) -> None:
            seen.append(marker.get())
            self._RecvmsgSelectorDatagramTransport__sock.recv(1024)

    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        rx = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        rx.setblocking(False)
        rx.bind(("::1", 0))
        tx = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        try:
            transport = FakeTransport(loop, rx)
            # Register from inside a context that has the marker set, exactly
            # as error_received does with _remote_being_sent_to.
            marker.set("set-while-sending")
            _rearm_reader(transport)

            tx.sendto(b"x", rx.getsockname()[:2])
            for _ in range(50):
                await asyncio.sleep(0.01)
                if seen:
                    break
        finally:
            with contextlib.suppress(Exception):
                loop.remove_reader(rx.fileno())
            rx.close()
            tx.close()

    asyncio.run(scenario())

    assert seen, "the re-armed reader never fired"
    assert seen[0] is None, (
        f"the re-armed reader ran with the registering context's ContextVars ({seen[0]!r}); "
        "it must be registered in a fresh contextvars.Context"
    )


def test_rearm_is_a_noop_on_a_closed_transport() -> None:
    """close() removes the reader on purpose; re-arming must not undo that.

    Both call sites can fire during teardown — an ICMP error already queued
    when the context is being shut down — and re-registering a reader for a
    closed socket would either resurrect a dead fd or, worse, attach to
    whatever fd number the OS has since handed out.
    """
    from src.mesh._aiocoap_patches import _rearm_reader

    class Closed:
        _loop = None
        _RecvmsgSelectorDatagramTransport__sock = None
        _RecvmsgSelectorDatagramTransport__sock_fileno = 7

    _rearm_reader(Closed())  # must not raise
    _rearm_reader(None)  # nor on the error_received path's getattr(self, "transport", None)
