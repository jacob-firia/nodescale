# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Production hardening patches for aiocoap 0.4.17.

Each patch is keyed to a specific upstream issue. When upstream lands a fix
and we bump aiocoap, remove the corresponding patch and the matching test in
tests/integration/mesh/test_aiocoap_patches_real.py.

DO NOT use this module to add behavior we want to differ from upstream for our
own reasons — that belongs in a wrapper. This module is ONLY for working around
known upstream bugs.

The wider recovery design this supports also lives in src/mesh/:
transport_errors.py classifies stuck-transport errnos, gateway.py resets the
aiocoap context in place behind a 120s debounce, and five consecutive
fleet-wide poll timeouts trigger a reset as well.
"""

from __future__ import annotations

import contextvars
import logging
import weakref
from typing import TYPE_CHECKING, Any

from aiocoap.transports.udp6 import MessageInterfaceUDP6
from aiocoap.util.asyncio.recvmsg import RecvmsgSelectorDatagramTransport

if TYPE_CHECKING:
    from collections.abc import Callable

log = logging.getLogger(__name__)

# Idempotency guard: track which patches have already been applied in this
# process. Keyed by short upstream-issue identifier.
_APPLIED: set[str] = set()

# Upstream callables replaced by a patch, keyed the same way. Kept so a test can
# restore genuine upstream behavior for the length of one assertion — proving a
# patch still fixes something is worth more than proving the patched code runs.
_ORIGINALS: dict[str, Callable[..., Any]] = {}


def _patched_fatal_error(self: Any, exc: Exception, message: str = "Fatal error on datagram transport") -> None:
    """Workaround for aiocoap issue #212.

    See https://github.com/chrysn/aiocoap/issues/212 (open upstream).

    aiocoap.util.asyncio.recvmsg.RecvmsgSelectorDatagramTransport calls
    self._fatal_error at three sites (errqueue read path, recvmsg read path,
    sendmsg write path) but the method is never defined on the class. The
    parent class BaseTransport does not define it either; only the asyncio
    _SelectorTransport does, and RecvmsgSelectorDatagramTransport deliberately
    does not inherit from _SelectorTransport because it needs recvmsg() with
    IPV6_RECVERR support for ICMPv6 error parsing on Linux (which
    _SelectorTransport does not provide).

    Without this patch, a sendmsg failure on a closed socket (typical when a
    Wi-SUN node has rebooted and its CoAP socket is unbound) cascades into a
    secondary AttributeError that escapes into aiocoap's framework, wedging
    the Context until the application-layer recovery in
    MeshGateway._perform_context_reset fires.

    Teardown is `self.close()`, not `self._force_close(exc)`: neither
    recvmsg.py nor asyncio.transports.BaseTransport defines the latter, so
    calling it would raise a fresh AttributeError from inside the handler for
    the original one. close() is the only teardown the class has: it schedules connection_lost, removes the
    reader and closes the socket. The remote-side socket is still closed (we
    cannot fix that from the gateway), but the Context stays usable for other
    peers.

    Removal condition: remove this function and its apply() call when
    aiocoap upstream defines _fatal_error on RecvmsgSelectorDatagramTransport
    (i.e., when `hasattr(RecvmsgSelectorDatagramTransport, "_fatal_error")`
    returns True on a fresh import before this patch is applied).
    """
    log.error(
        "aiocoap transport fatal error: %s: %s",
        message,
        exc,
        exc_info=True,
    )
    self.close()


def _rearm_reader(transport: Any) -> None:
    """Re-register the event loop's reader for ``transport``'s socket.

    Idempotent and safe to call on a closed transport (both guards below turn
    it into a no-op). The callback registered here is a faithful copy of the
    one aiocoap installs in ``RecvmsgSelectorDatagramTransport.__init__``,
    weakref included: holding a strong reference to the transport from a
    loop-owned callback would keep every transport alive across the watchdog's
    context rebuilds, trading a wedge for a leak.

    Registration happens inside a **fresh, empty** ``contextvars.Context``, and
    that detail is load-bearing. ``add_reader`` snapshots the calling context
    and replays it on every future invocation of the callback. One of our two
    call sites (``error_received``) runs inside ``MessageInterfaceUDP6.send``,
    where the ``_remote_being_sent_to`` ContextVar is set for the duration of
    the send — so registering from there would bake a non-None "currently
    sending to" into every subsequent read. The next inbound message that
    drains aiocoap's backlog then re-enters ``send`` and trips its own
    reentrancy assertion. (Production runs ``python -O``, which strips that
    assertion, so the symptom there would not be a crash but silent error
    misattribution to a stale remote — worse.) An empty context makes every
    ContextVar read back its default, which is what a reader callback
    registered at transport construction would have seen.
    """
    sock = getattr(transport, "_RecvmsgSelectorDatagramTransport__sock", None)
    loop = getattr(transport, "_loop", None)
    if sock is None or loop is None:
        return  # already closed; close() removed the reader on purpose
    fileno = transport._RecvmsgSelectorDatagramTransport__sock_fileno
    ref = weakref.ref(transport)

    def rr() -> None:
        t = ref()
        if t is not None:
            t._read_ready()

    def register() -> None:
        loop.remove_reader(fileno)
        loop.add_reader(fileno, rr)

    contextvars.Context().run(register)


def _patched_datagram_errqueue_received(self: Any, data: Any, ancdata: Any, flags: Any, address: Any) -> Any:
    """Re-arm the socket reader that an ICMPv6 error just silently killed.

    Not an aiocoap bug on its own — it is aiocoap's udp6 transport meeting
    libuv, and without it one node's ICMPv6 error stops the gateway hearing
    the whole mesh.

    The udp6 transport sets IPV6_RECVERR so the kernel reports ICMP errors on
    the socket's error queue; that is how a CoAP peer's "port unreachable" is
    surfaced. The side effect is that the socket raises POLLERR on epoll.
    libuv's uv__poll_io treats POLLERR as fatal for the watcher — it calls
    uv__io_stop() and uv__handle_stop() and reports UV_EBADF — so under uvloop
    (which uvicorn selects by default, and which the gateway image therefore
    runs) the fd is never polled again. asyncio's own selector loop just keeps
    reporting readability, which is why a test on the asyncio loop misses
    this: pytest runs the asyncio loop, production runs uvloop.

    The result on a gateway: one rebooting node's ICMPv6 port-unreachable
    stops the reader for *every* peer on the shared socket. The socket stays
    open, its receive queue climbs (tens of KB, as the local reproduction
    shows) and holds, the poll loop keeps sending, and nothing is
    ever read again until MeshGateway._perform_context_reset builds a new
    Context.

    This wrapper runs at the one moment the transport is provably still being
    called *and* an ICMP error has just been consumed, and re-registers the
    reader before handing off to upstream. Re-arming before the dispatch is
    deliberate: dispatch_error can raise (issue #421's over-broad cancellation
    walks user callbacks), and an exception there must not cost us the reader.

    Removal condition: remove when either side fixes it — aiocoap stops
    depending on level-triggered readability after an errqueue event, or libuv
    stops stopping the poll handle on POLLERR for a socket that has explicitly
    opted into error reporting. Verify with
    tests/integration/mesh/test_icmp_reader_death_repro.py, which pins the
    behavior on a real kernel under both loops.
    """
    _rearm_reader(self.transport)
    return _ORIGINALS["icmp_reader_stall.errqueue"](self, data, ancdata, flags, address)


def _patched_error_received(self: Any, exc: Exception) -> Any:
    """Same re-arm on the sibling path: an ICMP error surfaced by recvmsg().

    An error that is already pending when the ordinary recvmsg() runs comes
    back as an OSError there instead of through the error queue, so it reaches
    error_received without datagram_errqueue_received ever being called. The
    kernel state that stops libuv's watcher is identical either way, so the
    recovery has to be too.
    """
    _rearm_reader(getattr(self, "transport", None))
    return _ORIGINALS["icmp_reader_stall.error_received"](self, exc)


def apply() -> None:
    """Apply all production hardening patches.

    Idempotent: safe to call multiple times in the same process.
    Must be called before any aiocoap.Context.create_* invocation.
    The composition root in src/app.py lifespan does this once at startup.
    """
    if "issue_212" not in _APPLIED and not hasattr(RecvmsgSelectorDatagramTransport, "_fatal_error"):
        RecvmsgSelectorDatagramTransport._fatal_error = _patched_fatal_error  # type: ignore[attr-defined]
        _APPLIED.add("issue_212")
        log.info(
            "Applied aiocoap patch issue_212: "
            "RecvmsgSelectorDatagramTransport._fatal_error "
            "(workaround for upstream issue #212, "
            "https://github.com/chrysn/aiocoap/issues/212)"
        )

    # The `is not` guards are not belt-and-braces: this patch captures the
    # upstream callables it delegates to, so re-capturing an already-patched
    # method would make it delegate to itself. That is one cleared _APPLIED set
    # away — which is exactly what a test doing `mod._APPLIED.clear()` does.
    already_wrapped = (
        MessageInterfaceUDP6.datagram_errqueue_received is _patched_datagram_errqueue_received
        or MessageInterfaceUDP6.error_received is _patched_error_received
    )
    if "icmp_reader_stall" not in _APPLIED and not already_wrapped:
        _ORIGINALS["icmp_reader_stall.errqueue"] = MessageInterfaceUDP6.datagram_errqueue_received
        _ORIGINALS["icmp_reader_stall.error_received"] = MessageInterfaceUDP6.error_received
        MessageInterfaceUDP6.datagram_errqueue_received = _patched_datagram_errqueue_received  # type: ignore[method-assign]
        MessageInterfaceUDP6.error_received = _patched_error_received  # type: ignore[method-assign]
        _APPLIED.add("icmp_reader_stall")
        log.info(
            "Applied aiocoap patch icmp_reader_stall: "
            "MessageInterfaceUDP6 re-arms the socket reader after an ICMP "
            "error (libuv stops the poll handle on POLLERR; uvloop is the "
            "production event loop)"
        )
