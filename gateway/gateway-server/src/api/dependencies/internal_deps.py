# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Dependencies for the internal (`/api/internal`) router.

The internal endpoints are exempted from `AuthMiddleware` via `PUBLIC_PATHS`
(so a same-host sidecar can poll them without a session), which
means the source guard here is load-bearing: a deployment that sets
`API_HOST` beyond the loopback makes port 8080 reachable off the host, so an
unauthenticated `/api/internal/*` path would otherwise be off-host reachable. `require_loopback` restores that
boundary — same-host callers pass, everything else 403s.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request

from src.api.peer import LOOPBACK_HOSTS


def require_loopback(request: Request) -> None:
    """Reject any request that did not originate on the gateway host.

    A request passes only when its transport peer is loopback
    (`127.0.0.1` or `::1`) **and** it carries no `X-Forwarded-For` header.
    An `X-Forwarded-For` means a proxy hop happened (Caddy Route 3 already
    403s `/api/internal/*` at the proxy), so its presence proves the request
    did not originate same-host. A missing `request.client` is treated as
    untrusted and rejected.

    Raises:
        HTTPException(403): if the caller is not a same-host loopback client.
    """
    if request.headers.get("x-forwarded-for") is not None:
        raise HTTPException(status_code=403, detail="Forbidden")
    if request.client is None or request.client.host not in LOOPBACK_HOSTS:
        raise HTTPException(status_code=403, detail="Forbidden")


def get_alarm_resender(request: Request) -> Any:
    """The alarm-state resender the composition root put on ``app.state``.

    Raises:
        HTTPException(503): when it is not wired — the alarm-event emitter
        failed to wire, or the lifespan has not run.
    """
    resender = getattr(request.app.state, "alarm_resender", None)
    if resender is None:
        raise HTTPException(status_code=503, detail="Alarm resend is not available")
    return resender
