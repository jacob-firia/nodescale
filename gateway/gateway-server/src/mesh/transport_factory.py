# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Where the mesh transports are chosen.

The gateway talks to nodes through two transport classes, ``CoAPRPC`` and
``UDP6RPC``. Local development and the e2e suite need in-memory stand-ins
instead. A monkeypatch (rebinding ``src.mesh.coap_rpc.CoAPRPC`` before anything
imports the app) cannot be checked: a module that binds the class with a
``from`` import must be imported after the patch lands — a constraint invisible
from the call site, which is exactly how a harness ends up silently driving the
real transport and nobody notices until the sockets misbehave.

This module turns that ordering constraint into a lookup. ``service.py`` asks
for a transport at the moment it needs one, so an override registered at any
point before the service starts is honoured, and one registered afterwards is
visibly too late rather than quietly ignored.

The override is pushed *in* by the caller and never imported here: ``src.mesh``
is forbidden by contract from importing ``src.simulation``, and the mock
transports have no business shipping inside the production image. Dev and test
entry points own the wiring::

    from src.mesh.transport_factory import set_transport_overrides
    set_transport_overrides(coap=MockCoAPRPC, udp6=MockUDP6RPC)
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "clear_transport_overrides",
    "coap_transport",
    "get_transport_overrides",
    "set_transport_overrides",
    "udp6_transport",
]

_coap_override: Any | None = None
_udp6_override: Any | None = None


def set_transport_overrides(*, coap: Any | None = None, udp6: Any | None = None) -> None:
    """Install stand-in transport classes for local dev and tests.

    Passing ``None`` for either argument leaves that transport unchanged, so a
    caller can override one without knowing about the other. Call
    ``clear_transport_overrides`` to restore the real transports.
    """
    global _coap_override, _udp6_override
    if coap is not None:
        _coap_override = coap
    if udp6 is not None:
        _udp6_override = udp6


def clear_transport_overrides() -> None:
    """Drop any installed stand-ins. Safe to call when none are installed."""
    global _coap_override, _udp6_override
    _coap_override = None
    _udp6_override = None


def get_transport_overrides() -> tuple[Any | None, Any | None]:
    """Return ``(coap, udp6)`` overrides — ``None`` where the real class is in use.

    Exists so a harness or a diagnostic can *assert* which transports are live
    rather than inferring it from behaviour.
    """
    return _coap_override, _udp6_override


def coap_transport() -> Any:
    """The CoAP transport class to construct: the override, or the real one."""
    if _coap_override is not None:
        return _coap_override
    from src.mesh.coap_rpc import CoAPRPC

    return CoAPRPC


def udp6_transport() -> Any:
    """The UDP6 transport class to construct: the override, or the real one."""
    if _udp6_override is not None:
        return _udp6_override
    from src.mesh.udp6_rpc import UDP6RPC

    return UDP6RPC
