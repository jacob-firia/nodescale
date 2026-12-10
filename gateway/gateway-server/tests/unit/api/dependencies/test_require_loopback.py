# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the ``require_loopback`` source guard.

The internal ``/api/internal/*`` router is exempted from ``AuthMiddleware``
via ``PUBLIC_PATHS`` so a same-host sidecar can poll it
without a session. That bypass is only safe because every route on the
internal router additionally depends on ``require_loopback``: a same-host
loopback caller passes, and anything off-host (or proxied) gets a 403.

These are pure unit tests. ``require_loopback`` reads only ``request.client``
and ``request.headers``, both of which come straight off the ASGI scope, so we
drive each host / ``X-Forwarded-For`` case by handing the dependency a minimal
``Request`` with a hand-built scope — no socket, no event loop.

(``TestClient(app, client=(host, 0))`` would read more simply,
but the pinned Starlette 0.27 hardcodes the scope's ``client`` to
``["testclient", 50000]`` and has no ``client=`` kwarg — that API arrived in a
later release. Building the scope directly is the equivalent same-host peer
control on this version, and a stricter unit of the guard itself.)
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from src.api.dependencies.internal_deps import require_loopback


def _request(client: tuple[str, int] | None, headers: dict[str, str] | None = None) -> Request:
    """Build a minimal GET ``Request`` with the given transport peer + headers."""
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/internal/modbus-nodes",
            "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
            "client": client,
        }
    )


def test_loopback_ipv4_is_allowed() -> None:
    """A same-host IPv4 (127.0.0.1) caller with no XFF passes (returns None)."""
    assert require_loopback(_request(("127.0.0.1", 0))) is None


def test_loopback_ipv6_is_allowed() -> None:
    """A same-host IPv6 (::1) caller with no XFF passes (returns None)."""
    assert require_loopback(_request(("::1", 0))) is None


def test_off_host_client_is_rejected() -> None:
    """An off-host peer (10.0.0.5) is rejected with 403."""
    with pytest.raises(HTTPException) as exc_info:
        require_loopback(_request(("10.0.0.5", 0)))
    assert exc_info.value.status_code == 403


def test_loopback_with_x_forwarded_for_is_rejected() -> None:
    """A loopback peer carrying X-Forwarded-For is rejected with 403.

    An ``X-Forwarded-For`` proves a proxy hop happened, so the request did
    not originate same-host even though the transport peer is loopback.
    """
    with pytest.raises(HTTPException) as exc_info:
        require_loopback(_request(("127.0.0.1", 0), {"X-Forwarded-For": "1.2.3.4"}))
    assert exc_info.value.status_code == 403


def test_loopback_peer_after_proxy_rewrite_is_still_rejected() -> None:
    """The case where a peer-only check would wrongly admit.

    ``X-Forwarded-For: ::1`` from a same-host caller reaches this dependency
    already rewritten: uvicorn's ``ProxyHeadersMiddleware`` sees a trusted
    ``127.0.0.1`` socket peer, scans the XFF chain in reverse for the first host
    **not** in ``forwarded_allow_ips`` (which holds only ``127.0.0.1``), and
    lands on ``::1`` — which *is* in ``LOOPBACK_HOSTS``. So the scope this
    dependency receives has ``client == ("::1", 0)`` and a peer test alone
    passes. The XFF rejection is what still returns 403, and this asserts it.

    On a running gateway a peer-only check answers 200 and the real guard 403.
    Do not "simplify" this guard to a bare ``LOOPBACK_HOSTS`` membership test.
    """
    with pytest.raises(HTTPException) as exc_info:
        require_loopback(_request(("::1", 0), {"X-Forwarded-For": "::1"}))
    assert exc_info.value.status_code == 403


def test_missing_client_is_rejected() -> None:
    """A request with no transport peer (``request.client is None``) is rejected."""
    with pytest.raises(HTTPException) as exc_info:
        require_loopback(_request(None))
    assert exc_info.value.status_code == 403
