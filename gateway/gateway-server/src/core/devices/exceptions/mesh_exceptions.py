# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Mesh-transport domain exceptions for the devices bounded context.

Plain ``Exception`` subclasses — NO HTTP awareness. HTTP translation
lives in ``infrastructure/errors/handler_registrations.py``, so domain
exceptions stay framework-pure.
"""

from __future__ import annotations


class MeshNodeNotFoundError(Exception):
    """Raised when a device ID has no entry on the mesh network."""

    def __init__(self, device_id: str) -> None:
        self.device_id = device_id
        super().__init__(f"Device '{device_id}' not found on mesh network")


class MeshNodeOfflineError(Exception):
    """Raised when a mesh write or command targets an offline device."""

    def __init__(self, device_id: str) -> None:
        self.device_id = device_id
        super().__init__(f"Device '{device_id}' is offline")


class MeshServiceUnavailableError(Exception):
    """Raised when the mesh transport (gateway or RPC) is not initialized."""

    def __init__(self, detail: str = "Mesh service not initialized") -> None:
        self.message = detail
        super().__init__(detail)


class MeshCommandTimeoutError(Exception):
    """Raised when a CoAP RPC command gets no answer within its budget."""

    def __init__(self, command: str, timeout_seconds: float = 5.0) -> None:
        self.command = command
        self.timeout_seconds = timeout_seconds
        super().__init__(f"Command '{command}' timed out after {timeout_seconds}s")


class MeshNodeRpcError(Exception):
    """Device returned a non-success CoAP response code.

    Distinguishes application-level rejection (firmware doesn't recognize
    the verb, returns 4.04) from transport failure (timeout, NetworkError).
    Maps to HTTP 422 for 4.xx and 502 for 5.xx in handler_registrations.
    """

    def __init__(
        self,
        code: int,
        code_name: str,
        payload: bytes,
        uri: str,
        func_name: str,
    ) -> None:
        self.code = code
        self.code_name = code_name
        self.payload = payload
        self.uri = uri
        self.func_name = func_name
        super().__init__(f"Device at {uri} returned {code_name} for {func_name}: " f"{payload[:80]!r}")


class MeshTransportError(Exception):
    """Transient mesh transport error (DNS, network unreachable, etc.)
    that warrants a 502 Bad Gateway response with retry hint."""


class MeshTransportTransientError(Exception):
    """CoAP context is mid-restart. The next request should succeed.

    Mapped to HTTP 503 with a retry hint, matching the existing
    LibraryShutdown handling.
    """
