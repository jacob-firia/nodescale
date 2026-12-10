# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the PUBLIC_PATHS allowlist used by AuthMiddleware.

Two protections this file provides:

1. **Behavior**: a request to a path inside ``PUBLIC_PATHS`` reaches its
   route handler with no session cookie, while a request to any other
   ``/api/*`` path is short-circuited with 401 before routing.

2. **Tripwire**: the exact contents of the set are asserted, so any future
   PR that widens the allowlist has to update this test — forcing a
   conscious review of an additional unauthenticated path. PUBLIC_PATHS
   is a security-sensitive constant and silent additions are exactly the
   kind of change a code reviewer should be unable to miss.

These are pure unit tests — they build a minimal FastAPI app with only
``AuthMiddleware`` wired up, no ``create_app()``, no DB, no settings file.
The middleware reads ``get_settings()`` for ``DEV_DISABLE_AUTH``, so we
reset settings between tests via ``monkeypatch.setenv`` + ``reset_settings``.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.middleware.auth import AuthMiddleware
from src.core.auth.constants import PUBLIC_PATH_PREFIXES, PUBLIC_PATHS, is_public_path
from src.infrastructure.auth.session_store import SessionStore
from src.infrastructure.config import reset_settings


@pytest.fixture
def client(monkeypatch: Any) -> TestClient:
    """Build a minimal FastAPI app with AuthMiddleware and two test routes.

    The session_store is empty, so any session-required path returns 401
    rather than 503 (the "Service starting up" path in auth.py:93).
    """
    monkeypatch.setenv("DEV_DISABLE_AUTH", "false")
    reset_settings()

    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.state.session_store = SessionStore()

    @app.get("/api/health/ready")
    async def health_ready() -> dict[str, str]:
        return {"status": "ready"}

    @app.get("/api/v1/devices")
    async def devices() -> dict[str, list[str]]:
        return {"devices": []}

    # FastAPI decorators register handlers on the app but don't return them
    # in a way Pyright can track, so the names appear unused inside this
    # fixture. The trailing assignment below makes the usage explicit.
    _ = (health_ready, devices)

    return TestClient(app)


def test_health_ready_bypasses_auth(client: TestClient) -> None:
    """/api/health/ready is reachable without a session.

    The Caddy maintenance.html sidecar polls this endpoint from inside the
    Caddy container during an outage; it does not (and cannot) carry a
    session cookie. Regression here would silently break the user-facing
    "auto-redirect back to /login on recovery" behavior.
    """
    response = client.get("/api/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_authenticated_path_still_requires_session(client: TestClient) -> None:
    """Sanity check: a non-public /api path returns 401 with no session."""
    response = client.get("/api/v1/devices")
    assert response.status_code == 401
    # Body shape comes from AuthMiddleware (auth.py:89).
    assert response.json() == {"detail": "Not authenticated"}


def test_public_paths_set_is_exactly_these_nine() -> None:
    """Tripwire: any new entry in PUBLIC_PATHS has to come through this test.

    PUBLIC_PATHS is the entire surface that bypasses authentication. Adding
    a path here exposes it to unauthenticated callers on the public Tailscale
    interface — that's a security decision, not a cleanup decision. By pinning
    the set membership in a test, we force PRs that touch it to also touch
    this assertion, which surfaces the change in code review.

    If you're updating this test, you're widening the unauthenticated API
    surface. Justify the new entry in the PR description.

    ``/api/internal/modbus-nodes`` was added for a Modbus sidecar: it is polled
    by a same-host sidecar and cannot carry a session cookie.
    The middleware bypass is only safe because the internal router additionally
    guards every route with ``require_loopback`` (a same-host source check), so
    the endpoint is reachable on-host but 403s anything off-host.

    ``/api/v1/auth/assert`` redeems a cloud-signed assertion for a session, so it
    cannot itself require one — the same reason ``/login`` is here. It is public
    only in the cookie sense: every accepted request must carry a valid Ed25519
    signature from the cloud, an ``aud`` matching THIS gateway's serial, an
    unexpired one-hour window, and a ``jti`` that has never been redeemed. The
    gateway holds only public keys, so it can check that chain but can never
    forge it. It exists because the cloud proxy is exactly what may be broken
    when someone needs gateway access most.

    ``/api/v1/auth/agent-session`` is where an agent's host exchanges its agent
    token for a session, so it cannot require one either. Every accepted request
    carries a token signed by a key the gateway trusts (its own agent key, or a
    cloud's), for THIS gateway's serial, of the ``mcp`` purpose, unexpired and
    unrevoked.

    ``/api/internal/resync`` is how the same-host management sidecar passes on the
    cloud's request to resend the alarm state; the sidecar holds no session. Like
    ``modbus-nodes`` it is an exact entry, guarded by ``require_loopback``
    on its router, so it answers on-host and 403s anything off-host.

    ``/api/v1/setup/status`` and ``/api/v1/setup/claim`` are how a gateway with
    no owner gets its first one: no user exists, so no one can hold a session.
    The status says only whether the gateway is claimed. A claim needs the
    one-time setup code from gw-setup-code new (only its hash is stored),
    allows five wrong codes a minute, and is refused once an owner exists unless
    someone with host access issued a recovery code.

    ``/api/v1/auth/welcome`` is how a person an owner added or reset sets a
    password: they have none, so no session. It needs the one-time code the
    owner gave them, which names them, works once and stops after 7 days, and
    allows five wrong codes a minute from one address.
    """
    expected = {
        "/api/health",
        "/api/health/ready",
        "/api/v1/auth/login",
        "/api/v1/auth/logout",
        "/api/v1/auth/assert",
        "/api/v1/auth/agent-session",
        "/api/v1/setup/status",
        "/api/v1/setup/claim",
        "/api/v1/auth/welcome",
        "/api/internal/modbus-nodes",
        "/api/internal/resync",
    }
    assert expected == PUBLIC_PATHS


def test_public_path_prefixes_are_exactly_this_one() -> None:
    """Tripwire: the prefix allowlist is stricter than the exact one, and pinned harder.

    An exact entry in ``PUBLIC_PATHS`` exempts one endpoint. A prefix exempts
    **every endpoint anyone mounts under it, forever** — including ones written
    long after the exemption was justified. So a prefix is only admissible when
    the router owning it declares its guard at the *router* level, making the
    guard structural rather than something each new route must remember.

    ``/api/internal/diag/`` qualifies on that test:
    ``routers/internal/diag.py`` declares
    ``dependencies=[Depends(require_loopback)]`` on the router, so no route
    under the prefix can exist unguarded. It is a prefix rather than a list of
    exact paths because ``commission-trace/{node_mac}`` carries a path
    parameter and so has no fixed string to allowlist.

    It exists because the callers it serves cannot hold a credential: the
    management sidecar's heartbeat runs on a timer, and a break-glass SSH shell is usually opened
    because the cloud link that would mint a session is what broke. "Proven
    same-host" is safe only while the router-level guard holds. If you are
    adding a prefix here, say in the PR description which router-level guard
    makes it safe.
    """
    assert PUBLIC_PATH_PREFIXES == ("/api/internal/diag/",)


def test_is_public_path_matches_exact_entries_and_prefixes() -> None:
    """``is_public_path`` is the single decision point for both allowlists."""
    assert is_public_path("/api/health")
    assert is_public_path("/api/internal/diag/errors")
    # Path parameters are covered — the reason a prefix was needed at all.
    assert is_public_path("/api/internal/diag/commission-trace/00:11:22:33:44:55")
    assert not is_public_path("/api/v1/devices")
    assert not is_public_path("/api/v1/diag/errors")  # the admin lane is NOT exempt


def test_prefix_does_not_leak_to_adjacent_paths() -> None:
    """The trailing slash keeps the match from spilling onto sibling names.

    Without it, a future ``/api/internal/diagnostics`` — or anything else
    sharing the ``diag`` stem — would silently inherit an auth bypass it was
    never reviewed for.
    """
    assert not is_public_path("/api/internal/diagnostics")
    assert not is_public_path("/api/internal/diag")
    assert not is_public_path("/api/internal/diag-admin/errors")
