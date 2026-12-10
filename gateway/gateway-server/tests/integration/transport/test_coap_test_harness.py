# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Self-tests of the real-aiocoap test harness.

These verify that the harness itself produces realistic aiocoap
behavior. Without these, a bug in the harness is invisible to
all downstream tests.
"""

import asyncio
import errno

import aiocoap
import aiocoap.error
import pytest

from src.mesh.coap_rpc import WISUN_TIMING, CoAPRPC
from src.testing.coap_test_harness import assert_nstart_freed, requires_linux_dual_stack


@pytest.mark.integration
@pytest.mark.asyncio
async def test_fault_node_respond_with_not_found_returns_404(fault_node, coap_rpc_client: CoAPRPC) -> None:
    """A NOT_FOUND-configured fault node returns a real 4.04 response."""
    fault_node.configure_respond_with(aiocoap.NOT_FOUND, b"unknown verb")

    assert coap_rpc_client._context is not None
    request = aiocoap.Message(code=aiocoap.POST, uri=f"{fault_node.uri}/rpc", payload=b"")
    response = await coap_rpc_client._context.request(request).response

    assert int(response.code) == int(aiocoap.NOT_FOUND)
    assert response.payload == b"unknown verb"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_fault_node_econnrefused_produces_real_oserror_in_cause(fault_node, coap_rpc_client: CoAPRPC) -> None:
    """ECONNREFUSED from kernel ICMPv6 -> aiocoap NetworkError -> __cause__ chain."""
    target_uri = fault_node.uri
    await fault_node.simulate_econnrefused()

    assert coap_rpc_client._context is not None
    request = aiocoap.Message(code=aiocoap.POST, uri=f"{target_uri}/rpc", payload=b"")
    with pytest.raises(aiocoap.error.NetworkError) as exc_info:
        await coap_rpc_client._context.request(request).response

    cur: BaseException | None = exc_info.value
    found_errno = None
    while cur is not None:
        if isinstance(cur, OSError) and cur.errno == errno.ECONNREFUSED:
            found_errno = cur.errno
            break
        cur = cur.__cause__ or cur.__context__

    assert found_errno == errno.ECONNREFUSED, (
        "FaultNode.simulate_econnrefused must produce a real " "OSError(ECONNREFUSED) reachable via __cause__ chain"
    )


@pytest.mark.integration
@pytest.mark.asyncio
async def test_fault_node_shutdown_during_request_raises_library_shutdown(fault_node, coap_rpc_client: CoAPRPC) -> None:
    """Mid-request shutdown produces a real LibraryShutdown to the client.

    `LibraryShutdown` is raised by aiocoap on outstanding outgoing requests
    when the *client's own* context shuts down (see
    `aiocoap.tokenmanager.TokenManager.shutdown`). The fault-node's
    `shutdown_context_mid_request` arms the server to abort once a request
    arrives; we additionally schedule a client-side shutdown via the wrapper
    so the in-flight outgoing request is cancelled with a real
    `LibraryShutdown` rather than a server-side `NetworkError`.
    """
    await fault_node.shutdown_context_mid_request()
    fault_node.configure_hang_forever()  # ensure the request is in-flight long enough

    assert coap_rpc_client._context is not None

    async def _shutdown_client() -> None:
        await asyncio.sleep(0.1)
        await coap_rpc_client.shutdown()
        # Clear the context reference so the fixture's finalizer is a no-op
        # rather than double-shutting-down the already-dead aiocoap context.
        coap_rpc_client._context = None

    shutdown_task = asyncio.create_task(_shutdown_client())

    request = aiocoap.Message(code=aiocoap.POST, uri=f"{fault_node.uri}/rpc", payload=b"")
    try:
        with pytest.raises(aiocoap.error.LibraryShutdown):
            await coap_rpc_client._context.request(request).response
    finally:
        await shutdown_task


@pytest.mark.integration
@pytest.mark.asyncio
async def test_fault_node_hang_forever_causes_timeout(fault_node, coap_rpc_client: CoAPRPC) -> None:
    """A hanging handler causes a TimeoutError when wrapped in wait_for."""
    fault_node.configure_hang_forever()

    assert coap_rpc_client._context is not None
    request = aiocoap.Message(code=aiocoap.POST, uri=f"{fault_node.uri}/rpc", payload=b"")
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.5):
            await coap_rpc_client._context.request(request).response


@pytest.mark.integration
@pytest.mark.asyncio
async def test_assert_nstart_freed_passes_when_slot_is_free(fault_node, coap_rpc_client: CoAPRPC) -> None:
    """After a successful round-trip, the NSTART slot is free."""
    fault_node.configure_respond_with(aiocoap.CHANGED)

    assert coap_rpc_client._context is not None
    request = aiocoap.Message(code=aiocoap.POST, uri=f"{fault_node.uri}/rpc")
    await coap_rpc_client._context.request(request).response

    # Should return without raising
    await assert_nstart_freed(coap_rpc_client, fault_node.uri, timeout=2.0)


@pytest.mark.integration
@pytest.mark.asyncio
@requires_linux_dual_stack
async def test_restart_context_preserves_wrapper_identity(
    coap_rpc_server: CoAPRPC,
) -> None:
    """The wrapper-stable refactor: restart_context replaces the inner
    aiocoap context but preserves the CoAPRPC wrapper identity, so
    external holders (notably MeshService._rpc) keep working.

    The test test_perform_context_reset_preserves_rpc_wrapper_identity
    uses AsyncMock; this one uses real aiocoap.

    Linux-only: ``restart_context`` rebinds to ``("::", listen_port)``
    (the production dual-stack bind). aiocoap rejects ``::`` on macOS
    where ``IPV6_V6ONLY`` defaults differ.
    """
    original_wrapper = coap_rpc_server
    original_site = coap_rpc_server.site
    original_handlers = coap_rpc_server._rpc_handlers
    original_listen_port = coap_rpc_server.listen_port
    original_context = coap_rpc_server._context

    await coap_rpc_server.restart_context()

    assert coap_rpc_server is original_wrapper, "wrapper identity changed"
    assert coap_rpc_server.site is original_site, "site replaced"
    assert coap_rpc_server._rpc_handlers is original_handlers, "handlers replaced"
    assert coap_rpc_server.listen_port == original_listen_port, "port changed"
    assert coap_rpc_server._context is not original_context, "inner context not actually replaced"
    assert coap_rpc_server._context is not None, "context left None after restart"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_fault_node_respond_once_then_hang(fault_node, coap_rpc_client: CoAPRPC) -> None:
    """First request gets a real response; every subsequent request hangs.

    Proves the 'node works once, then goes silent' shape at the harness level:
    the second request gets no response, so a bounded wait raises TimeoutError.
    The concrete ``aiocoap.error.ConRetransmitsExceeded`` that this silence
    provokes from a real retransmitting client is asserted end-to-end in
    tests/integration/mesh/test_coap_dedup_faultnode_repro.py.
    """
    fault_node.configure_respond_once_then_hang()

    assert coap_rpc_client._context is not None

    # First request: a real CoAP response comes back.
    first = aiocoap.Message(code=aiocoap.POST, uri=f"{fault_node.uri}/rpc", payload=b"")
    first_response = await coap_rpc_client._context.request(first).response
    assert int(first_response.code) == int(aiocoap.CHANGED)

    # Second request: the handler hangs, so wrapping it in a short timeout
    # raises TimeoutError (no response is ever sent).
    second = aiocoap.Message(code=aiocoap.POST, uri=f"{fault_node.uri}/rpc", payload=b"")
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.5):
            await coap_rpc_client._context.request(second).response


@pytest.mark.integration
@pytest.mark.asyncio
async def test_fault_node_go_silent_then_resume(fault_node, coap_rpc_client: CoAPRPC) -> None:
    """Explicit go_silent() establishes real silence; resume() brings the node back.

    The silence→resume pair is the foundation of the fleet-recovery test
    (tests/integration/mesh/test_context_reset_real.py): a node must be
    able to go unreachable and then reachable again on the *same port*. The
    silent probe goes through ``send_rpc_with_timeout`` so the abandoned
    exchange is cancelled and its NSTART slot freed — awaiting the raw response
    future and walking away would leak the slot and block the post-resume
    request behind it.
    """
    fault_node.configure_respond_with(aiocoap.CHANGED)

    # Live: a request round-trips.
    await coap_rpc_client.send_rpc(fault_node.uri, "ping", [])

    # Silent: the same request now gets no response within a bounded wait.
    await fault_node.go_silent()
    with pytest.raises((TimeoutError, aiocoap.error.ConRetransmitsExceeded)):
        await coap_rpc_client.send_rpc_with_timeout(fault_node.uri, "ping", [], timeout=0.5, timing=WISUN_TIMING)

    # Resumed: round-trips again on the same port, and the slot is free.
    await fault_node.resume()
    await coap_rpc_client.send_rpc(fault_node.uri, "ping", [])
    await assert_nstart_freed(coap_rpc_client, fault_node.uri)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_fault_node_respond_on_signal_parks_until_release(fault_node, coap_rpc_client: CoAPRPC) -> None:
    """respond_on_signal parks the handler until release(), with no sleeps.

    Foundation for the same-node serialization test: a test can hold one
    exchange open deterministically (wait_until_blocked instead of a timing
    guess) and only then decide when the response is allowed out.
    """
    fault_node.configure_respond_on_signal()

    task = asyncio.create_task(coap_rpc_client.send_rpc(fault_node.uri, "ping", []))
    await fault_node.wait_until_blocked()
    assert fault_node.signal_handler_entries == 1
    assert not task.done(), "request must stay parked until release()"

    fault_node.release()
    await asyncio.wait_for(task, timeout=2.0)
