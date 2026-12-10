# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Encapsulate RPC messages over UDP IPv6, using standard CBOR encoding with multicast support."""

import asyncio
import logging
import socket
import time
from collections.abc import Awaitable, Callable
from typing import Any, Optional

import cbor2

from src.mesh.rpc_limits import MAX_RPC_REQUEST_BYTES
from src.mesh.transport_health import Udp6ListenerSnapshot
from src.mesh.wire import ADVERTISE_PORT

log = logging.getLogger(__name__)

# Define a type hint for RPC handler functions
RPCHandler = Callable[[tuple[Any, ...], list[Any]], Awaitable[None]]


class UDP6Message:
    """
    A simple message class to mimic aiocoap.Message structure for compatibility
    """

    def __init__(self, payload: bytes, remote: tuple[str, int]):
        self.payload = payload
        self.remote = remote


class UDP6RPC:
    """
    A class to handle RPC calls over UDP IPv6 using CBOR encoding with multicast support.
    """

    def __init__(
        self,
        transport: Optional[asyncio.DatagramTransport] = None,
        protocol: Optional[asyncio.DatagramProtocol] = None,
        mock_transport: Optional[Any] = None,
    ) -> None:
        self._transport = transport
        self._protocol = protocol
        self._mock_transport = mock_transport  # For testing with MockUDPTransport
        self._rpc_handlers: dict[str, RPCHandler] = {}
        self._server_task: Optional[asyncio.Task[Any]] = None
        # Listener-health bookkeeping. Populated by ``create_server`` and
        # mutated by the inner protocol's ``connection_lost``. The watchdog
        # in ``MeshGateway._udp6_watchdog_loop`` reads ``listener_dead`` to decide
        # whether to call ``restart_listener``. Server-mode bind tuple is
        # preserved so the listener can be recreated in place without the
        # caller needing to pass it again.
        self._bind: Optional[tuple[str, int]] = None
        self._reuse_addr: bool = False
        self._interface: Optional[str] = None
        self._multicast_group: Optional[str] = None
        self._listener_dead: bool = False
        self._listener_started_at: Optional[float] = None
        self._last_registration_received_at: Optional[float] = None
        self._send_failure_count: int = 0

    @property
    def listener_dead(self) -> bool:
        """Whether the kernel closed the listening socket under us (``connection_lost``)."""
        return self._listener_dead

    def listener_snapshot(self) -> Udp6ListenerSnapshot:
        """The listener's health, for the diagnostics."""
        return Udp6ListenerSnapshot(
            bind=self._bind,
            listener_dead=self._listener_dead,
            listener_started_at=self._listener_started_at,
            last_registration_received_at=self._last_registration_received_at,
            send_failure_count=self._send_failure_count,
        )

    @classmethod
    async def create_server(
        cls,
        bind: tuple[str, int] = ("::", ADVERTISE_PORT),
        reuse_addr: bool = False,  # noqa: FBT001, FBT002
        interface: Optional[str] = None,
        multicast_group: Optional[str] = None,
    ) -> "UDP6RPC":
        """
        Create a UDP6RPC instance with a server bound to the specified address.

        Args:
            bind: Tuple of (host, port) to bind the server to (IPv6 address or '::' for all)
            reuse_addr: Allow multiple servers to bind to the same address (for multicast listening)
            interface: Network interface name for multicast (e.g., 'tun0')
            multicast_group: IPv6 multicast address to join (e.g., 'ff02::1')

        Returns:
            UDP6RPC instance with initialized server
        """
        log.debug(
            f"Creating IPv6 UDP server on [{bind[0]}]:{bind[1]}, reuse_addr={reuse_addr}, "
            f"interface={interface}, multicast_group={multicast_group}"
        )

        rpc = cls()
        # Preserve the construction parameters so ``restart_listener`` can
        # recreate the inner transport in place without the caller having
        # to re-supply them. Symmetric with ``CoAPRPC.restart_context``,
        # which preserves ``listen_port`` for the same reason.
        rpc._bind = bind
        rpc._reuse_addr = reuse_addr
        rpc._interface = interface
        rpc._multicast_group = multicast_group

        await rpc._open_listener()

        return rpc

    async def _open_listener(self) -> None:
        """Open (or reopen) the inner UDP transport using preserved params.

        Used by ``create_server`` for first-time setup and by
        ``restart_listener`` for in-place recovery. Mirrors the original
        socket-option logic in ``create_server``: SO_REUSEADDR / SO_REUSEPORT
        for multicast listening, and IPV6_JOIN_GROUP for explicit or implicit
        multicast addresses.
        """
        if self._bind is None:
            raise RuntimeError("UDP6RPC has no preserved bind; call create_server first")

        bind = self._bind
        reuse_addr = self._reuse_addr
        interface = self._interface
        multicast_group = self._multicast_group

        loop = asyncio.get_event_loop()

        if reuse_addr:
            # Create IPv6 socket with SO_REUSEADDR for multicast listening
            sock = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)

            # Join multicast group if specified
            multicast_addr = multicast_group or (bind[0] if bind[0].startswith("ff") else None)
            if multicast_addr and interface:
                try:
                    if_index = socket.if_nametoindex(interface)
                    # Join the multicast group
                    mreq = socket.inet_pton(socket.AF_INET6, multicast_addr) + if_index.to_bytes(4, "little")
                    sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_JOIN_GROUP, mreq)
                    log.debug(f"Joined multicast group {multicast_addr} on interface {interface}")
                except OSError:
                    log.exception(f"Failed to join multicast group {multicast_addr} on interface {interface}")
                    raise
            elif multicast_addr:
                log.warning(f"Multicast address {multicast_addr} specified but no interface provided")

            # Join multicast group if listening on multicast address
            if bind[0].startswith("ff"):  # IPv6 multicast addresses start with 'ff'
                if interface:
                    try:
                        if_index = socket.if_nametoindex(interface)
                        # Join the multicast group
                        mreq = socket.inet_pton(socket.AF_INET6, bind[0]) + if_index.to_bytes(4, "little")
                        sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_JOIN_GROUP, mreq)
                        log.debug(f"Joined multicast group {bind[0]} on interface {interface}")
                    except OSError:
                        log.exception(f"Failed to join multicast group on interface {interface}")
                        raise
                else:
                    log.warning("Multicast address specified but no interface provided")

            sock.bind(bind)

            transport, protocol = await loop.create_datagram_endpoint(
                lambda: UDP6RPC._UDP6ServerProtocol(self), sock=sock
            )
        else:
            transport, protocol = await loop.create_datagram_endpoint(
                lambda: UDP6RPC._UDP6ServerProtocol(self),
                local_addr=bind,
                family=socket.AF_INET6,
            )

        self._transport = transport
        self._protocol = protocol
        # Stamped on every bind, so a watchdog-driven restart_listener() resets
        # it. That makes "uptime" mean time since the listener last came up —
        # which is the number an operator wants when asking whether the mesh
        # has been quietly re-binding underneath them.
        self._listener_started_at = time.time()

    async def restart_listener(self) -> None:
        """Replace the inner UDP6 transport in place.

        Symmetric with ``CoAPRPC.restart_context``. Preserves the wrapper
        identity, the registered RPC handlers (held on ``self._rpc_handlers``,
        which the inner protocol reads through the owner reference), and the
        bind tuple. Used by ``MeshGateway._udp6_watchdog_loop`` to recover
        from a kernel-reported listener death.
        """
        if self._bind is None:
            raise RuntimeError("UDP6RPC has no preserved bind; cannot restart")

        log.warning(f"🔄 Restarting UDP6 listener on {self._bind}")
        if self._transport:
            self._transport.close()
        self._transport = None
        self._protocol = None

        # Allow the kernel to fully release the socket. Mirrors the 1s
        # defensive sleep in CoAPRPC.restart_context — UDP needs less
        # because there's no graceful shutdown handshake, but we still
        # give the OS a moment to reap the descriptor before rebinding.
        await asyncio.sleep(0.5)

        await self._open_listener()
        self._listener_dead = False
        log.warning("✅ UDP6 listener restarted")

    @classmethod
    async def create_client(cls) -> "UDP6RPC":
        """
        Create a UDP6RPC instance for sending requests only.

        Returns:
            UDP6RPC instance for client operations
        """
        log.debug("Creating IPv6 UDP client")
        return cls()

    @classmethod
    async def create_with_mock_transport(cls, mock_transport: Any) -> "UDP6RPC":
        """
        Create a UDP6RPC instance with a mock transport for testing.

        Args:
            mock_transport: MockUDPTransport instance

        Returns:
            UDP6RPC instance configured to use mock transport
        """
        log.debug("Creating IPv6 UDP client with mock transport")
        return cls(mock_transport=mock_transport)

    def register_handler(self, func_name: str, handler: RPCHandler) -> None:
        """Register a coroutine to handle a specific RPC function name."""
        log.debug(f"Registering IPv6 UDP RPC handler for function: '{func_name}'")
        self._rpc_handlers[func_name] = handler

    async def send_rpc(
        self,
        destination_uri: str,
        func_name: str,
        args: list[Any],
        multicast: bool = False,  # noqa: FBT001, FBT002
        interface: Optional[str] = None,
        source: Optional[str] = None,
    ) -> Any:
        """
        Sends an RPC call to a specified UDP IPv6 destination.

        Args:
            destination_uri: The destination in format "udp6://[host]:port" or "[host]:port"
            func_name: The name of the remote function to call.
            args: A list of arguments for the function.
            multicast: Whether to send as multicast (enables specific multicast options)
            interface: Network interface for multicast (e.g., 'tun0')
            source: The address to send from. ``None`` lets the kernel choose,
                which is right when the interface has one usable address. A
                receiver that replies to the source it saw (a node learning
                where the gateway is from an advertisement) needs an address
                that does not move, so a caller that has one pins it here.

        Returns:
            None (UDP is fire-and-forget, no response expected in this implementation)
        """
        # Parse destination URI
        host, port = self._parse_destination(destination_uri)

        # Encode the RPC call using CBOR (same format as CoAP version)
        payload = cbor2.dumps([func_name, args])

        log.debug(f"Sending IPv6 RPC '{func_name}' to [{host}]:{port}, multicast={multicast}")

        # If using mock transport for testing, use that instead of real socket
        if self._mock_transport:
            await self._mock_transport.sendto(payload, (host, port))
            return None

        # Create a temporary UDP IPv6 socket for sending
        loop = asyncio.get_event_loop()

        # Create IPv6 socket
        sock = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        try:
            # Configure multicast options if needed
            if multicast or host.startswith("ff"):  # IPv6 multicast addresses start with 'ff'
                if interface:
                    try:
                        if_index = socket.if_nametoindex(interface)
                        # Set the multicast interface
                        sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_IF, if_index)
                        log.debug(f"Set multicast interface to {interface} (index: {if_index})")
                    except OSError as e:
                        log.warning(f"Failed to set multicast interface {interface}: {e}")

                # Set multicast hop limit to a high value to accommodate deep mesh networks
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_HOPS, 64)
                log.debug("Enabled IPv6 multicast options")

            # Bind to the pinned source, or let the kernel choose one
            sock.bind((source or "::", 0))

            transport, protocol = await loop.create_datagram_endpoint(lambda: asyncio.DatagramProtocol(), sock=sock)

            try:
                try:
                    transport.sendto(payload, (host, port))
                except OSError as exc:
                    self._send_failure_count += 1
                    log.warning(
                        "UDP6 send to [%s]:%d failed (errno=%s): %s",
                        host,
                        port,
                        exc.errno,
                        exc,
                    )
                    raise
                # For compatibility with CoAP version, return a completed future
                future: asyncio.Future[None] = asyncio.Future()
                future.set_result(None)
                return future
            finally:
                transport.close()
        finally:
            sock.close()

    def _parse_destination(self, destination_uri: str) -> tuple[str, int]:
        """
        Parse destination URI and return (host, port) tuple for IPv6.
        Supports formats: "udp6://[host]:port", "[host]:port", "host:port"
        """
        if destination_uri.startswith("udp6://"):
            # Remove protocol prefix
            uri = destination_uri[7:]
        elif destination_uri.startswith("udp://"):
            # Also accept udp:// prefix for compatibility
            uri = destination_uri[6:]
        else:
            uri = destination_uri

        # Parse IPv6 address and port
        if uri.startswith("["):
            # Format: [host]:port
            if "]:" not in uri:
                raise ValueError(f"Invalid IPv6 address format in URI: {destination_uri}")
            bracket_end = uri.find("]:")
            host = uri[1:bracket_end]  # Remove brackets
            port_str = uri[bracket_end + 2 :]
            try:
                port = int(port_str)
            except ValueError:
                raise ValueError(f"Invalid port in URI: {destination_uri}") from None
        elif ":" in uri and uri.count(":") > 1:
            # IPv6 address without brackets - assume no port, use default
            host = uri
            port = ADVERTISE_PORT
        elif ":" in uri:
            # Format: host:port (for simple cases)
            host, port_str = uri.rsplit(":", 1)
            try:
                port = int(port_str)
            except ValueError:
                raise ValueError(f"Invalid port in URI: {destination_uri}") from None
        else:
            # Just host, use default port
            host = uri
            port = ADVERTISE_PORT

        return host, port

    async def shutdown(self) -> None:
        """Close the UDP transport. Symmetric with CoAPRPC.shutdown.

        Clears self._transport so any subsequent send attempt fails
        explicitly rather than racing a closed transport.
        """
        if self._transport:
            old = self._transport
            self._transport = None
            old.close()
            log.info("IPv6 UDP transport shut down")

    class _UDP6ServerProtocol(asyncio.DatagramProtocol):
        """Internal UDP IPv6 protocol to handle incoming RPC requests.

        Holds a back-reference to its owning ``UDP6RPC`` so that it can
        update listener-health bookkeeping (``_listener_dead``,
        ``_last_registration_received_at``) on the wrapper. Reads
        ``_rpc_handlers`` through the same reference, which means
        ``register_handler`` calls on the wrapper are visible after a
        ``restart_listener`` swap with no re-registration required.
        """

        def __init__(self, owner: "UDP6RPC") -> None:
            self._owner = owner
            self._background_tasks: set[asyncio.Task[Any]] = set()

        @property
        def _handlers(self) -> dict[str, RPCHandler]:
            return self._owner._rpc_handlers

        def connection_made(self, transport: Any) -> None:
            self.transport = transport
            log.debug("IPv6 UDP server protocol connection made")

        def datagram_received(self, data: bytes, addr: tuple[Any, ...]) -> None:
            """Handle incoming UDP datagram containing RPC request."""
            log.debug(f"Received IPv6 UDP datagram from [{addr[0]}]:{addr[1]}")
            if len(data) > MAX_RPC_REQUEST_BYTES:
                log.warning(f"Refused a {len(data)}-byte RPC datagram from [{addr[0]}]:{addr[1]}: too large")
                return

            # If address is link-local, convert to ULA. The rest of the source
            # (its scope id) stays: it is the only thing that says which
            # interface a link-local sender is on, and a handler that refuses
            # senders off the mesh reads it.
            if addr[0].startswith("fe80:"):
                ula_host = "fd12:3456::" + addr[0].split("fe80::")[-1]
                addr = (ula_host, *addr[1:])

            # Process the RPC request asynchronously
            task = asyncio.create_task(self._handle_rpc_request(data, addr))
            self._background_tasks.add(task)
            task.add_done_callback(self._background_tasks.discard)

        async def _handle_rpc_request(self, data: bytes, remote_addr: tuple[Any, ...]) -> None:
            """Process an incoming RPC request."""
            try:
                # 1. Decode payload using cbor2 (same format as CoAP version)
                payload_data = cbor2.loads(data)

                # 2. Validate payload structure
                if not isinstance(payload_data, list) or len(payload_data) != 2:
                    raise ValueError("Invalid RPC payload structure")  # noqa: TRY301

                func_name, args = payload_data
                if not isinstance(func_name, str) or not isinstance(args, list):
                    raise TypeError("Invalid RPC types for func_name or args")  # noqa: TRY301

            except (cbor2.CBORError, ValueError, TypeError) as e:
                log.warning(f"Bad RPC request from [{remote_addr[0]}]:{remote_addr[1]}: {e}")
                return

            log.debug(f"Received IPv6 RPC from [{remote_addr[0]}]:{remote_addr[1]}: {func_name}({args})")

            # 3. Dispatch to the registered handler
            if func_name in self._handlers:
                handler_coro = self._handlers[func_name]
                # Run the handler in the background
                try:
                    await handler_coro(remote_addr, args)
                except Exception:
                    log.exception(f"Error executing RPC handler for '{func_name}'")
                else:
                    # Record successful "register" arrivals so the watchdog
                    # can detect a silently dead listener (advertisements
                    # going out, no registrations coming in). Imported
                    # lazily to keep the hot path free of import cost when
                    # clock is unused; ``epoch`` is a cheap wall-clock read.
                    if func_name == "register":
                        from src.core.shared.clock import epoch

                        self._owner._last_registration_received_at = epoch()

            else:
                log.warning(f"No handler for RPC function '{func_name}' from [{remote_addr[0]}]:{remote_addr[1]}")

        def error_received(self, exc: Exception) -> None:
            self._owner._send_failure_count += 1
            log.error(f"IPv6 UDP protocol error: {exc}")

        def connection_lost(self, exc: Optional[Exception]) -> None:
            if exc:
                log.error(f"IPv6 UDP connection lost: {exc}")
                self._owner._listener_dead = True
                # Surface the failure on the diagnostic endpoints
                # (``errors``, ``error_stats``, ``error_rate``) so an
                # operator sees a HIGH-severity record instead of a silent
                # log line. Imported lazily because ``connection_lost``
                # may fire during interpreter shutdown when the import
                # graph is partially torn down.
                try:
                    from src.core.observability.error_record import ErrorRecord
                    from src.core.observability.severity import Severity
                    from src.core.shared.clock import epoch
                    from src.infrastructure.errors.error_store import get_error_store

                    store = get_error_store()
                    if store is not None:
                        store.record(
                            ErrorRecord(
                                timestamp=epoch(),
                                error_code="listener_connection_lost",
                                severity=Severity.HIGH,
                                component="mesh.udp6",
                                message=str(exc),
                            )
                        )
                except Exception:
                    log.exception("Failed to record listener_connection_lost ErrorRecord")
            else:
                log.debug("IPv6 UDP connection closed")
