# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Encapsulate RPC messages over CoAP, using standard CBOR encoding."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Optional

import aiocoap
import aiocoap.error
import aiocoap.resource as resource
import cbor2
from aiocoap.numbers.constants import TransportTuning

from src.mesh.observability_decorators import log_coap_rpc
from src.mesh.rpc_limits import MAX_RPC_REQUEST_BYTES
from src.mesh.wire import COAP_PORT

log = logging.getLogger(__name__)

# Define a standard content format for CBOR
CBOR_CONTENT_FORMAT = 60

# Define a type hint for RPC handler functions
RPCHandler = Callable[[aiocoap.Message, list[Any]], Awaitable[Any]]

# The full read: about 1 KB, many 6LoWPAN fragments, and sent to every node at
# once after a gateway or wsbrd restart. Its round trip is not the node's: it
# is always sent as a probe and never sampled into the node's RTO.
_BULK_VERBS = ("fget",)


@dataclass(frozen=True)
class MeshTiming:
    """How long one mesh's CoAP exchanges may take: what a node's RTO may be, and a probe's wait.

    A node's own round trips set its RTO (:class:`NodeRto`); the mesh sets the
    bounds, because a ten-hop Wi-SUN row and a one-hop Thread node differ by
    two orders of magnitude, and so does the cost of waiting out the wrong
    one. Every failed poll of a silent node runs the retry tail, and it takes
    ``max_failed_polls`` of them to call the node offline. Each border-router
    adapter declares its mesh's (``Capabilities.timing``), and the mesh's
    sweep polls with it.

    Attributes:
        rto_floor_sec: The shortest RTO, above the queueing jitter of a busy node.
        rto_ceiling_sec: The longest, so a slow node stays pollable.
        probe_ack_timeout_sec: A probe's one frame waits this to 1.5 times this.
    """

    rto_floor_sec: float
    rto_ceiling_sec: float
    probe_ack_timeout_sec: float

    @property
    def probe_wait_sec(self) -> float:
        """The longest one frame waits for its answer. A poll still running past it is in its retry tail."""
        return _ProbeTuning(self).MAX_TRANSMIT_WAIT


#: Wi-SUN, on a large mesh: a ``get`` round trip is typically a few seconds
#: and under ten at the tail; deep rows can take 30 s and more to answer ICMP
#: echo, and a full read in a restart storm can take over a minute.
WISUN_TIMING = MeshTiming(rto_floor_sec=3.0, rto_ceiling_sec=30.0, probe_ack_timeout_sec=30.0)

#: Thread: a poll of a node one hop away takes tens of milliseconds at
#: ``wpan0``, a terminal command a few hundred milliseconds end to end, and a
#: fragmented 1000-byte round trip up to about a second with the node scanning
#: at 50 % duty. The probe wait leaves room for a mesh's full reads
#: after a restart, sent to every node at once. A silent node is offline after
#: three polls of 4.5, 9 and 18 s at most.
THREAD_TIMING = MeshTiming(rto_floor_sec=1.0, rto_ceiling_sec=4.0, probe_ack_timeout_sec=8.0)


class _ProbeTuning(TransportTuning):
    """One frame and a long wait, when there is no round trip to time against.

    Used for an offline node, for a node not yet measured, and for the bulk
    ``fget``. ``ConRetransmitsExceeded`` fires after ``uniform(ACK_TIMEOUT,
    1.5 × ACK_TIMEOUT)``, the mesh's ``probe_ack_timeout_sec``. A retransmit
    inside that window would land while the first frame's answer is still in
    flight, and a node that answers retransmits would send a second copy of the response.
    """

    reliability = True
    MAX_RETRANSMIT = 0

    def __init__(self, timing: MeshTiming) -> None:
        self.ACK_TIMEOUT = timing.probe_ack_timeout_sec


class _NodeTuning(TransportTuning):
    """Reliable CoAP tuning for an answering node: its own RTO, one retransmit.

    The node answers a retransmitted request from its response cache, so a
    retransmit recovers a lost request *and* a lost response. The exchange
    gives up after ``ACK_TIMEOUT × 3 × [1, 1.5]``.
    """

    reliability = True
    MAX_RETRANSMIT = 1

    def __init__(self, ack_timeout: float) -> None:
        self.ACK_TIMEOUT = ack_timeout


class NodeRto:
    """RFC 6298 retransmission timeout for one node, from its own CoAP round trips.

    One timeout for every node is too long for hop 1 and too short for hop 12;
    this is the standard self-adjusting rule instead. A sample is
    taken only from an exchange that cannot have been retransmitted — it
    finished inside ``ACK_TIMEOUT``, or its tuning never retransmits — because a
    replayed response is indistinguishable from the original (Karn). A timeout
    doubles the RTO until a clean sample resets it.

    Until the first sample there is no RTO, and the node is sent probes. The
    RTO is kept within its mesh's floor and ceiling (:class:`MeshTiming`).
    """

    _ALPHA = 1 / 8
    _BETA = 1 / 4
    _K = 4

    def __init__(self, timing: MeshTiming) -> None:
        self.floor_sec = timing.rto_floor_sec
        self.ceiling_sec = timing.rto_ceiling_sec
        self.srtt: float | None = None
        self.rttvar: float | None = None
        self.rto: float | None = None

    def on_sample(self, rtt: float) -> None:
        if self.srtt is None or self.rttvar is None:
            self.srtt, self.rttvar = rtt, rtt / 2
        else:
            self.rttvar = (1 - self._BETA) * self.rttvar + self._BETA * abs(self.srtt - rtt)
            self.srtt = (1 - self._ALPHA) * self.srtt + self._ALPHA * rtt
        self.rto = self._clamp(self.srtt + self._K * self.rttvar)

    def on_timeout(self) -> None:
        if self.rto is not None:
            self.rto = self._clamp(2 * self.rto)

    def _clamp(self, rto: float) -> float:
        return min(max(rto, self.floor_sec), self.ceiling_sec)


# Headroom past aiocoap's own give-up so the asyncio deadline never fires first:
# the exchange ends on aiocoap's ``ConRetransmitsExceeded``, which feeds the
# node's RTO, not on a TimeoutError from the wrapper.
_DEADLINE_SLACK_SEC = 2.0


class CoAPRPC:
    """
    A class to handle RPC calls over CoAP using CBOR encoding.
    Manages both the CoAP context and RPC functionality.
    """

    def __init__(
        self,
        context: Optional[aiocoap.Context] = None,
        port: int = 0,
        traffic_logger: Optional[Any] = None,
    ) -> None:
        self._context = context
        self._rpc_handlers: dict[str, RPCHandler] = {}
        self.listen_port = port
        self.traffic_logger = traffic_logger  # Optional CoAPTrafficLogger instance
        # Keyed by URI: a node that rejoins at a new address starts from the seed.
        self._rto: dict[str, NodeRto] = {}

        # Create the site and add the RPC resource
        self.site = resource.Site()
        self.site.add_resource(["rpc"], self._RpcResource(self._rpc_handlers))

    @classmethod
    async def create_server(cls, bind: Optional[tuple[str, int]] = None) -> "CoAPRPC":
        """
        Create a CoAPRPC instance with a server context bound to the specified address.

        Args:
            bind: Tuple of (host, port) to bind the server to.
                  Default is ('::' to bind to all IPv6/IPv4 interfaces

        Returns:
            CoAPRPC instance with initialized server context
        """
        # Use provided binding or default to dual-stack
        if bind is None:
            bind = ("::", COAP_PORT)

        log.debug(f"Creating CoAP server on {bind[0]}:{bind[1]}")

        # Create server context with proper IPv6 support
        # When binding to ::, this should accept both IPv4 and IPv6 connections
        context = await aiocoap.Context.create_server_context(
            site=None,  # Will be set by CoAPRPC
            bind=bind,
        )

        rpc = cls(context, bind[1])
        context.serversite = rpc.site
        return rpc

    @classmethod
    async def create_client(cls) -> "CoAPRPC":
        """
        Create a CoAPRPC instance with a client context for sending requests only.

        Returns:
            CoAPRPC instance with initialized client context
        """
        log.debug("Creating CoAP client context")
        context = await aiocoap.Context.create_client_context()
        return cls(context)

    def register_handler(self, func_name: str, handler: RPCHandler) -> None:
        """Register a coroutine to handle a specific RPC function name."""
        log.debug(f"Registering CoAP RPC handler for function: '{func_name}'")
        self._rpc_handlers[func_name] = handler

    def _cancel_request(self, request_handle: Any, uri: str) -> None:
        """Cancel an aiocoap request, cleaning up internal exchange state.

        Cancels the response Future, which triggers aiocoap's internal
        _response_cancellation_handler to stop retransmissions and free
        the NSTART=1 congestion slot for this remote.
        """
        try:
            # Cancel the response Future — this is the proper cleanup path.
            # It triggers aiocoap's _response_cancellation_handler which
            # cancels the internal _runner task and calls _stop_interest()
            # on the transport pipe, freeing the NSTART=1 slot.
            if hasattr(request_handle, "response") and not request_handle.response.done():
                request_handle.response.cancel()
                log.debug(f"Cancelled CoAP response future for {uri}")

            # Also cancel observation if present (for future observe requests)
            if getattr(request_handle, "observation", None) is not None:
                request_handle.observation.cancel()
                log.debug(f"Cancelled CoAP observation for {uri}")

        except Exception as exc:  # noqa: BLE001 — best-effort cleanup; must not mask the original exception
            log.debug(f"Error during CoAP request cleanup for {uri}: {exc}")

    @staticmethod
    def _decode_rpc_response(payload: bytes, destination_uri: str) -> Any:
        """Decode a CBOR response payload, returning None on failure."""
        try:
            return cbor2.loads(payload)
        except cbor2.CBORError as e:
            log.warning(
                "Failed to decode CBOR response from %s with payload [%s]: %s",
                destination_uri,
                payload[:20],
                e,
            )
            return None

    @log_coap_rpc
    async def send_rpc(
        self,
        destination_uri: str,
        func_name: str,
        args: list[Any],
        response_expected: bool = True,  # noqa: FBT001, FBT002
        *,
        transport_tuning: TransportTuning | type[TransportTuning] | None = None,
    ) -> Any:
        """
        Sends an RPC call to a specified CoAP destination and returns the decoded response.

        Args:
            destination_uri: The full CoAP URI (e.g., "coap://127.0.0.1").
            func_name: The name of the remote function to call.
            args: A list of arguments for the function.
            response_expected: Whether a response is expected (default: True)

        Returns:
            The decoded response payload if present, or None if no payload.

        Raises:
            asyncio.CancelledError: If the request is cancelled (properly cleans up aiocoap state)
        """
        if self._context is None:
            raise RuntimeError("CoAP context not initialized. Use create_server() or create_client() class methods.")

        # Serialize the RPC.
        payload = cbor2.dumps([func_name, args])

        # For IPv6 link-local addresses, we might need to add interface specifier
        full_uri = destination_uri + "/rpc"

        # Callers may pass an explicit tuning (send_rpc_with_timeout passes the
        # node's own); otherwise default by reliability.
        if transport_tuning is None:
            transport_tuning = aiocoap.Reliable if response_expected else aiocoap.Unreliable

        request = aiocoap.Message(
            code=aiocoap.POST,
            uri=full_uri,
            payload=payload,
            transport_tuning=transport_tuning,
            content_format=CBOR_CONTENT_FORMAT,
        )

        log.debug(f"Sending RPC '{func_name}' to {full_uri}")

        # Store the request handle so we can cancel it if needed
        request_handle = None

        try:
            # For fire-and-forget, don't wait for response
            if not response_expected:
                # Just send the request without waiting for response
                self._context.request(request)
                return None

            # Store the request handle for cancellation
            request_handle = self._context.request(request)
            response = await request_handle.response

        except asyncio.CancelledError:
            if request_handle is not None:
                self._cancel_request(request_handle, destination_uri)
            raise

        except BaseException as exc:
            if request_handle is not None:
                self._cancel_request(request_handle, destination_uri)
            if isinstance(exc, aiocoap.error.NetworkError):
                log.warning("CoAP network error sending RPC '%s' to %s: %s", func_name, destination_uri, exc)
            else:
                log.exception("Unexpected error sending RPC '%s' to %s", func_name, destination_uri)
            raise

        if not response.code.is_successful():
            from src.core.devices.exceptions import MeshNodeRpcError

            raise MeshNodeRpcError(
                code=int(response.code),
                code_name=response.code.name_printable,
                payload=response.payload,
                uri=destination_uri,
                func_name=func_name,
            )

        if response.payload:
            log.debug(f"RPC payload size req/resp: {len(payload)}/{len(response.payload)}")
            return self._decode_rpc_response(response.payload, destination_uri)
        return None

    def _node_rto(self, destination_uri: str, timing: MeshTiming) -> NodeRto:
        return self._rto.setdefault(destination_uri, NodeRto(timing))

    def _tuning_for(self, destination_uri: str, func_name: str, *, probe: bool, timing: MeshTiming) -> TransportTuning:
        rto = self._node_rto(destination_uri, timing).rto
        if probe or func_name in _BULK_VERBS or rto is None:
            return _ProbeTuning(timing)
        return _NodeTuning(rto)

    def attempt_timeout(
        self,
        destination_uri: str,
        configured: float,
        func_name: str,
        *,
        probe: bool = False,
        timing: MeshTiming,
    ) -> float:
        """Seconds one attempt at this node may take: its exchange's give-up time, plus slack.

        The configured timeout can lengthen this but never shorten it. It is a
        backstop for an exchange aiocoap has lost track of; below the tuning's
        span it would abandon exchanges the transport is still waiting on.
        """
        tuning = self._tuning_for(destination_uri, func_name, probe=probe, timing=timing)
        return max(configured, tuning.MAX_TRANSMIT_WAIT + _DEADLINE_SLACK_SEC)

    def _observe(
        self,
        destination_uri: str,
        func_name: str,
        tuning: TransportTuning,
        elapsed: Optional[float],
        timing: MeshTiming,
    ) -> None:
        """Feed one exchange's outcome to the node's RTO (``elapsed`` None = gave up)."""
        if func_name in _BULK_VERBS:
            return
        rto = self._node_rto(destination_uri, timing)
        if elapsed is None:
            if tuning.MAX_RETRANSMIT > 0:
                rto.on_timeout()
        elif tuning.MAX_RETRANSMIT == 0 or elapsed < tuning.ACK_TIMEOUT:
            rto.on_sample(elapsed)

    async def send_rpc_with_timeout(
        self,
        destination_uri: str,
        func_name: str,
        args: list[Any],
        timeout: float,
        *,
        response_expected: bool = True,
        probe: bool = False,
        timing: MeshTiming,
    ) -> Any:
        """send_rpc wrapped with task ownership and per-node timing.

        Owns the create_task/wait_for/cancel-on-timeout dance so callers
        don't repeat it. Translates the ``_context = None`` race window
        (during ``restart_context``) to ``MeshTransportTransientError`` so
        callers see a recoverable 503 rather than an opaque 500.

        Timing: a confirmable request to a measured node is sent with that
        node's :class:`NodeRto` and one retransmit (``_NodeTuning``), and every
        clean answer refines it. A node not yet measured, and every ``fget``,
        get one frame and the mesh's probe wait (``_ProbeTuning``) instead.
        ``probe=True`` is for a node that is not answering: the probe wait and
        no retry — the caller already retries it on its own schedule.
        ``timing`` is the node's mesh's (:class:`MeshTiming`).

        ``timeout`` is raised to :meth:`attempt_timeout`, so ``wait_for``
        never fires before aiocoap's own give-up.
        """
        # Lazy import to avoid coupling the mesh slice to core at module
        # top — same pattern used by ``send_rpc`` for ``MeshNodeRpcError``.
        from src.core.devices.exceptions import MeshTransportTransientError

        tuning = self._tuning_for(destination_uri, func_name, probe=probe, timing=timing) if response_expected else None
        deadline = (
            self.attempt_timeout(destination_uri, timeout, func_name, probe=probe, timing=timing) if tuning else timeout
        )
        started = asyncio.get_running_loop().time()
        task = asyncio.create_task(
            self.send_rpc(
                destination_uri,
                func_name,
                args,
                response_expected=response_expected,
                transport_tuning=tuning,
            )
        )
        try:
            result = await asyncio.wait_for(task, timeout=deadline)
        except aiocoap.error.ConRetransmitsExceeded:
            if tuning is not None:
                self._observe(destination_uri, func_name, tuning, None, timing)
            raise
        except (RuntimeError, AttributeError) as err:
            # The not-initialized RuntimeError from send_rpc's guard, or an
            # AttributeError from a future regression — both indicate a
            # restart_context window. Translate to a recoverable error.
            raise MeshTransportTransientError("CoAP context restart in progress") from err
        finally:
            if not task.done():
                task.cancel()
                # Reaped with asyncio.wait rather than awaited under
                # suppress(CancelledError). This runs in a finally, so a
                # cancellation aimed at *this* coroutine can land on the
                # await; suppressing it there would consume the caller's
                # cancel and leave it waiting on work it asked to stop.
                # asyncio.wait raises neither.
                await asyncio.wait({task})
        if tuning is not None:
            self._observe(destination_uri, func_name, tuning, asyncio.get_running_loop().time() - started, timing)
        return result

    async def send_post(
        self,
        destination_uri: str,
        path: str,
        payload: bytes,
        content_format: int = CBOR_CONTENT_FORMAT,
    ) -> tuple[Any, ...]:
        """Send generic CoAP POST request and return response.

        This is a low-level transport method. Protocol-specific logic (parsing,
        validation) belongs in higher-level modules.

        Args:
            destination_uri: CoAP URI of the node (e.g., "coap://[::1]:5683")
            path: Resource path (e.g., "/resource/path")
            payload: Request payload bytes
            content_format: Content format code (default: CBOR)

        Returns:
            Tuple of (response_code: int, response_payload: bytes)
            Response code is the CoAP code as integer (e.g., 68 for 2.04 CHANGED)

        Raises:
            RuntimeError: If CoAP context not initialized
            asyncio.CancelledError: If the request is cancelled (properly cleans up aiocoap state)
            Exception: On network errors
        """
        if self._context is None:
            raise RuntimeError("CoAP context not initialized")

        full_uri = destination_uri + path
        request = aiocoap.Message(code=aiocoap.POST, uri=full_uri, payload=payload)
        request.opt.content_format = content_format

        # Store the request handle for cancellation
        request_handle = None

        try:
            request_handle = self._context.request(request)
            response = await request_handle.response

        except asyncio.CancelledError:
            if request_handle is not None:
                self._cancel_request(request_handle, full_uri)
            raise

        except BaseException as exc:
            if request_handle is not None:
                self._cancel_request(request_handle, full_uri)
            if isinstance(exc, aiocoap.error.NetworkError):
                log.warning("CoAP network error posting to %s: %s", full_uri, exc)
            raise

        return (int(response.code), response.payload or b"")

    async def shutdown(self) -> None:
        """Shutdown the CoAP context gracefully.

        Clears self._context after shutdown so any subsequent send_rpc
        raises RuntimeError('CoAP context not initialized') from the
        guard at line 154 instead of LibraryShutdown from a half-dead
        context. Symmetric with restart_context().
        """
        if self._context:
            old = self._context
            self._context = None
            await old.shutdown()
            log.debug("CoAP context shut down")

    async def restart_context(self) -> None:
        """Replace the inner aiocoap context in place.

        Used by ``MeshGateway._perform_context_reset()`` to clear stuck CoAP
        transport state without invalidating external references to this
        ``CoAPRPC`` instance. Because the wrapper object identity is preserved,
        every holder (notably ``MeshService._rpc``, set in ``start()`` and
        never refreshed) automatically sees the new context with no
        coordination required.

        ``self.site``, ``self._rpc_handlers``, ``self.listen_port``, and
        ``self.traffic_logger`` are all wrapper-level state and survive the
        swap untouched. The ``_RpcResource`` inside ``self.site`` holds
        ``_rpc_handlers`` by reference, so handler routing is preserved
        without any re-registration.
        """
        old_context = self._context
        # Fail fast: any concurrent send_rpc that races the restart raises
        # RuntimeError('CoAP context not initialized') from the guard at
        # line 154 (or AttributeError if the guard ever races the swap),
        # rather than calling into the dead context. The polling loop's
        # exception handling already retries; send_command's helper
        # translates both to MeshTransportTransientError → 503.
        self._context = None

        if old_context is not None:
            try:
                await old_context.shutdown()
                log.debug("Old CoAP context shut down")
            except OSError as exc:
                # Matches the granularity of
                # MeshGateway._perform_context_reset — shutdown's expected
                # failure modes are socket-level. Anything else propagates
                # to the outer try/except in _perform_context_reset.
                log.warning("Error during CoAP context shutdown: %s", exc)

        # Defensive sleep — aiocoap's shutdown() synchronously waits for the
        # transport's connection_lost() before returning, and SO_REUSEPORT is
        # set on the socket on Linux, so port re-binding is safe immediately.
        # The 1s sleep matches the historical behavior of
        # ``MeshGateway._perform_context_reset`` which this method replaced.
        await asyncio.sleep(1)

        bind = ("::", self.listen_port)
        log.debug(f"Recreating CoAP server context on {bind[0]}:{bind[1]}")
        new_context = await aiocoap.Context.create_server_context(
            site=None,  # site is wrapper-level; attached explicitly below
            bind=bind,
        )
        new_context.serversite = self.site
        self._context = new_context
        log.debug("CoAP context restarted in place; wrapper identity preserved")

    class _RpcResource(resource.Resource):
        """Internal aiocoap resource to handle incoming /rpc POST requests."""

        def __init__(self, handlers: dict[str, RPCHandler]):
            super().__init__()
            self._handlers = handlers

        async def render_post(self, request: aiocoap.Message) -> aiocoap.Message:
            remote_addr = request.remote.uri
            if len(request.payload) > MAX_RPC_REQUEST_BYTES:
                log.warning(f"Refused a {len(request.payload)}-byte RPC request from {remote_addr}: too large")
                return aiocoap.Message(code=aiocoap.REQUEST_ENTITY_TOO_LARGE)

            try:
                # Decode payload using cbor2
                data = cbor2.loads(request.payload)

                # Validate payload structure
                if not isinstance(data, list) or len(data) != 2:
                    raise ValueError("Invalid RPC payload structure")  # noqa: TRY301

                func_name, args = data
                if not isinstance(func_name, str) or not isinstance(args, list):
                    raise TypeError("Invalid RPC types for func_name or args")  # noqa: TRY301

            except (cbor2.CBORError, ValueError, TypeError) as e:
                log.warning(f"Bad RPC request from {remote_addr}: {e}")
                return aiocoap.Message(code=aiocoap.BAD_REQUEST, payload=str(e).encode())

            log.debug(f"Received RPC from {request.remote.uri}: {func_name}({args})")

            # Dispatch to the registered handler
            if func_name in self._handlers:
                handler_coro = self._handlers[func_name]
                try:
                    # Await the handler to get its return value
                    result = await handler_coro(request, args)

                    # If handler returns a value, use it as response payload
                    if result is not None:
                        # Serialize the result using CBOR
                        response_payload = cbor2.dumps(result)
                        return aiocoap.Message(
                            code=aiocoap.CONTENT,
                            payload=response_payload,
                            content_format=CBOR_CONTENT_FORMAT,
                        )
                    # If no return value, send acknowledgment without payload
                    return aiocoap.Message(code=aiocoap.CHANGED)

                except Exception as e:
                    log.exception(f"Handler for '{func_name}' raised exception")
                    error_msg = f"Handler error: {e!s}"
                    return aiocoap.Message(code=aiocoap.INTERNAL_SERVER_ERROR, payload=error_msg.encode())
            else:
                log.warning(f"No handler for RPC function '{func_name}' from {remote_addr}")
                return aiocoap.Message(code=aiocoap.NOT_FOUND)
