# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The diagnostic reads for same-host callers.

The identical route set to ``/api/v1/diag``, mounted under ``/api/internal/diag``
behind ``require_loopback`` instead of the owner role. Bodies come from
``register_diag_routes``, so the two lanes cannot diverge.

**Why a second lane exists.** Some diagnostic callers run *on* the gateway and
cannot hold a credential: the management sidecar's heartbeat lifts mesh telemetry on a timer,
and a break-glass SSH shell is often opened precisely because the cloud link
that would mint a session is what broke. An admin-only lane alone would shut
them out, so this lane serves them on proof of being on the same host.

**Why the bypass is safe.** ``PUBLIC_PATH_PREFIXES`` exempts this prefix from
``AuthMiddleware``, which would be a real hole on its own wherever ``API_HOST``
puts port 8080 beyond the loopback. Three things close it, and the
first is the load-bearing one:

1. ``require_loopback`` is declared on the **router**, so every route under the
   prefix is source-guarded by construction rather than by remembering. A route
   added here later cannot opt out of the guard; that is what makes exempting a
   whole prefix defensible where exempting a whole prefix generally is not.
2. ``require_loopback`` rejects any request carrying ``X-Forwarded-For``, so a
   proxied request cannot masquerade as same-host.
3. Caddy Route 3 403s ``/api/internal/*`` at the edge, so the prefix is not
   reachable through the normal ingress at all.

**On-box callers must dial 8080, not 8000.** gateway-server binds
``127.0.0.1:8080``; Caddy owns ``:8000`` and blocks this prefix. A same-host
sidecar sets its gateway URL to ``http://localhost:8080``.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from src.api.dependencies.internal_deps import require_loopback
from src.api.routers.diag_routes import register_diag_routes

router = APIRouter(
    prefix="/api/internal/diag",
    include_in_schema=False,
    dependencies=[Depends(require_loopback)],
)

register_diag_routes(router)
