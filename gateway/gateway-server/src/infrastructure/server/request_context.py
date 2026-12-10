# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Request context management using contextvars.

Provides request-scoped context propagation for request IDs and other
per-request state. Thread-safe and async-safe.
"""

from contextvars import ContextVar

# Context variable for request ID propagation
request_id_var: ContextVar[str] = ContextVar("request_id", default="unknown")


def get_request_id() -> str:
    """Get the current request ID from context.

    Returns:
        Request ID string, or "unknown" if not set
    """
    return request_id_var.get()


def set_request_id(request_id: str) -> None:
    """Set the request ID in context.

    Args:
        request_id: Request ID to set
    """
    request_id_var.set(request_id)


# Operator-command attribution. Captured per-request by middleware
# (``actor``/``auth_source`` in AuthMiddleware where ``request.state.user`` is
# assigned, ``client_ip`` in RequestIdMiddleware from proxy headers) and read at
# the command-emission boundary so the values ride onto DeviceEvent/Command —
# mirroring how ``request_id`` is captured and threaded.
actor_var: ContextVar[str] = ContextVar("actor", default="unknown")
client_ip_var: ContextVar[str] = ContextVar("client_ip", default="unknown")
auth_source_var: ContextVar[str] = ContextVar("auth_source", default="unknown")


def get_actor() -> str:
    """Get the authenticated username from context, or "unknown" if not set."""
    return actor_var.get()


def set_actor(actor: str) -> None:
    """Set the authenticated username in context."""
    actor_var.set(actor)


def get_client_ip() -> str:
    """Get the client IP from context, or "unknown" if not set."""
    return client_ip_var.get()


def set_client_ip(client_ip: str) -> None:
    """Set the client IP in context."""
    client_ip_var.set(client_ip)


def get_auth_source() -> str:
    """Get the auth source ("cloud"|"session"|"dev") from context, or "unknown"."""
    return auth_source_var.get()


#: The auth sources of an agent's session: a token this gateway minted, one a
#: trusted cloud signed, or a person's agent key. None can be set by the client.
AGENT_AUTH_SOURCES = frozenset({"agent", "cloud-assert-agent", "agent-key"})


def is_agent_request() -> bool:
    """Whether the request comes from an agent's session (its auth source, never a body field)."""
    return get_auth_source() in AGENT_AUTH_SOURCES


def set_auth_source(auth_source: str) -> None:
    """Set the auth source in context."""
    auth_source_var.set(auth_source)
