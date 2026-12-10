# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Real-aiocoap integration test for the _aiocoap_patches issue #212 workaround.

Uses the FaultNode harness to drive a real aiocoap transport to the state
where aiocoap's recvmsg transport calls self._fatal_error. With the patch
applied, the Context survives. Without the patch, aiocoap would raise
AttributeError on the transport (issue #212).
"""

from __future__ import annotations

import asyncio
import errno
from typing import TYPE_CHECKING

import aiocoap.error
import pytest

from src.mesh._aiocoap_patches import apply as apply_patches
from src.mesh.transport_errors import stuck_transport_errno

if TYPE_CHECKING:
    from src.mesh.coap_rpc import CoAPRPC
    from src.testing.coap_test_harness import FaultNode

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def ensure_patches_applied() -> None:
    """Apply aiocoap patches before any test in this module."""
    apply_patches()


@pytest.mark.asyncio
async def test_issue_212_fatal_error_does_not_cascade(
    fault_node: FaultNode,
    coap_rpc_client: CoAPRPC,
) -> None:
    """With the patch applied, a fatal transport error does not cascade to AttributeError.

    Steps:
    1. Confirm the patch is applied (RecvmsgSelectorDatagramTransport has _fatal_error).
    2. Drive the FaultNode to close its socket (simulate_econnrefused).
    3. Send a CoAP request from the client to the now-closed peer.
    4. Verify the error surfaces as a NetworkError with ECONNREFUSED in the cause
       chain — NOT as an AttributeError referencing _fatal_error.
    5. Verify the gateway Context remains usable for subsequent requests (no wedge).
    """
    from aiocoap.util.asyncio.recvmsg import RecvmsgSelectorDatagramTransport

    # Precondition: patch must be applied
    assert hasattr(
        RecvmsgSelectorDatagramTransport, "_fatal_error"
    ), "ensure_patches_applied fixture did not apply the patch"

    target_uri = fault_node.uri

    # Step 2: close the FaultNode's socket (simulates ECONNREFUSED from a rebooted node)
    await fault_node.simulate_econnrefused()

    # Step 3 + 4: the request should raise a NetworkError (not AttributeError)
    with pytest.raises(aiocoap.error.NetworkError) as exc_info:
        await coap_rpc_client.send_rpc(target_uri, "get", [])

    # The errno-walking helper must detect ECONNREFUSED somewhere in the chain
    detected = stuck_transport_errno(exc_info.value)
    assert detected == errno.ECONNREFUSED, (
        f"Expected ECONNREFUSED in cause chain, got {detected}. " f"Exception: {exc_info.value!r}"
    )

    # Step 5: Context must still be usable (send to a different peer works)
    # We create a second FaultNode just for the alive check — it will succeed
    # because no fault has been injected on it.
    # (This implicitly verifies the peer's failure stayed local to that peer.)
    # If the Context is wedged, the next call to any peer would hang or raise
    # a non-NetworkError exception. We just verify we can send without wedging
    # by sending to a loopback port that won't respond (timeout is ok).
    import socket

    s = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    try:
        s.bind(("::1", 0))
        _other_port = s.getsockname()[1]
    finally:
        s.close()

    other_uri = f"coap://[::1]:{_other_port}/rpc"
    with pytest.raises((aiocoap.error.NetworkError, aiocoap.error.RequestTimedOut)):
        # A timeout or network error is fine — we just don't want AttributeError
        # or a hang that would indicate the Context is wedged.
        await asyncio.wait_for(
            coap_rpc_client.send_rpc(other_uri, "get", []),
            timeout=3.0,
        )


# ---------------------------------------------------------------------------
# issue #212, driven for real
#
# The ECONNREFUSED test above never reaches _fatal_error: that error arrives as
# an OSError, which recvmsg.py routes to `error_received`, so the patched method
# is imported, asserted present, and never executed. These two drive it.
# ---------------------------------------------------------------------------


def _udp6_transport(rpc: CoAPRPC) -> object:
    """The RecvmsgSelectorDatagramTransport behind a CoAPRPC, or skip."""
    from aiocoap.transports.udp6 import MessageInterfaceUDP6

    # Context -> TokenManager -> MessageManager -> MessageInterfaceUDP6 -> transport.
    # aiocoap builds one RequestInterface per transport (tcp, tls, ws, udp6);
    # only the udp6 one owns a RecvmsgSelectorDatagramTransport.
    for iface in getattr(rpc._context, "request_interfaces", []):
        message_manager = getattr(iface, "token_interface", None)
        message_interface = getattr(message_manager, "message_interface", None)
        if isinstance(message_interface, MessageInterfaceUDP6):
            transport = getattr(message_interface, "transport", None)
            if transport is not None:
                return transport
    pytest.skip("no udp6 transport in this context (platform does not use it)")
    raise AssertionError("unreachable")


@pytest.mark.asyncio
async def test_issue_212_fatal_error_closes_the_transport(coap_rpc_client: CoAPRPC) -> None:
    """Calling _fatal_error tears the transport down instead of raising.

    Upstream leaves the method undefined, so the bare call is an
    AttributeError; the first version of our patch then called
    ``self._force_close(exc)``, which is *also* undefined on this class, so the
    handler for the original failure raised its own AttributeError. This test
    exists because neither of those defects could have been caught by a test
    that only checks ``hasattr``.
    """
    # Give the context a moment to finish building its transports.
    await asyncio.sleep(0.05)
    transport = _udp6_transport(coap_rpc_client)

    transport._fatal_error(RuntimeError("synthetic transport failure"))  # type: ignore[attr-defined]

    assert transport._RecvmsgSelectorDatagramTransport__sock is None, (
        "_fatal_error must close the transport's socket; a transport that "
        "survives its own fatal error keeps a dead reader registered"
    )
    # Idempotent: close() short-circuits on an already-closed transport, so a
    # second fatal error (a queued write failing after the read failed) is safe.
    transport._fatal_error(RuntimeError("second failure"))  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_issue_212_fatal_error_reached_through_read_ready(coap_rpc_client: CoAPRPC) -> None:
    """The real call site: a non-OSError out of recvmsg inside _read_ready.

    recvmsg.py catches OSError separately and routes it to error_received; only
    an *unexpected* exception reaches _fatal_error. Without the patch this
    raises AttributeError from inside the event loop's reader callback, where
    nothing catches it usefully.
    """
    await asyncio.sleep(0.05)
    transport = _udp6_transport(coap_rpc_client)

    class ExplodingSocket:
        def __init__(self, real: object) -> None:
            self._real = real

        def __getattr__(self, name: str) -> object:
            return getattr(self._real, name)

        def recvmsg(self, *args: object, **kwargs: object) -> object:
            raise ValueError("synthetic non-OSError from recvmsg")

    real_sock = transport._RecvmsgSelectorDatagramTransport__sock
    transport._RecvmsgSelectorDatagramTransport__sock = ExplodingSocket(real_sock)  # type: ignore[attr-defined]

    # Must not raise: the patch turns the AttributeError cascade into a clean
    # teardown of this one transport.
    transport._read_ready()

    assert (
        transport._RecvmsgSelectorDatagramTransport__sock is None
    ), "an unexpected read error must close the transport via _fatal_error"
