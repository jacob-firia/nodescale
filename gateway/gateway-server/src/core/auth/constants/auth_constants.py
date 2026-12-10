# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Authentication constants."""

# Paths that bypass authentication middleware.
#
# Anything added here is reachable without a session cookie or X-Cloud-User
# header — keep the set minimal and add a comment justifying each entry.
# The set is locked under test in tests/unit/api/middleware/test_auth_public_paths.py
# so new additions surface in code review.
PUBLIC_PATHS = {
    "/api/health",  # Liveness probe — process-up only; used by Docker HEALTHCHECK
    "/api/health/ready",  # Readiness probe — DB-up; polled by Caddy maintenance.html
    "/api/v1/auth/login",  # The login endpoint itself can't require a session
    "/api/v1/auth/logout",  # Idempotent; allows clearing a stale cookie even without a valid session
    # Redeeming a cloud-signed assertion is how a session is obtained when the
    # cloud proxy is down, so it cannot itself require one. Unauthenticated in
    # the cookie sense only: every request must carry a valid Ed25519 signature
    # from the cloud, bound to THIS gateway's serial, inside its one-hour
    # expiry, and usable exactly once (assertion_jti).
    "/api/v1/auth/assert",
    # An agent's host exchanges its agent token for a session here, so it
    # cannot itself require one. Every request must carry a token signed by a
    # key the gateway trusts, for THIS gateway's serial, of the mcp purpose,
    # unexpired and unrevoked.
    "/api/v1/auth/agent-session",
    # Claiming a gateway that has no owner yet, so no one can hold a session:
    # the status says whether to ask for the setup code, and the claim spends
    # the one-time code (only its hash is stored; five wrong codes a minute,
    # then 429; refused once an owner exists unless a host issued a recovery
    # code). See src/core/auth/first_owner.py.
    "/api/v1/setup/status",
    "/api/v1/setup/claim",
    # A person an owner added or reset has no password yet, so cannot hold a
    # session: they set one here with the one-time code the owner gave them.
    # The code names the person, works once and stops after 7 days (only its
    # hash is stored); five wrong codes a minute from one address, then 429,
    # on a limit of its own. See src/core/auth/one_time_codes.py.
    "/api/v1/auth/welcome",
    # Polled by a same-host sidecar; not session-guarded but
    # source-guarded by require_loopback (src/api/dependencies/internal_deps.py).
    "/api/internal/modbus-nodes",
    # The cloud's request to resend the alarm state, passed on by the same-host
    # management sidecar, which holds no session. Source-guarded by require_loopback
    # on its router (src/api/routers/internal/resync.py).
    "/api/internal/resync",
}

# Path *prefixes* that bypass authentication middleware.
#
# Held separately from PUBLIC_PATHS, and far more sparingly: an exact path
# exempts one endpoint, a prefix exempts every endpoint anyone mounts under it
# from now on. Only add a prefix when the router owning it guards every route
# at the router level, so a future route cannot join the prefix without the
# guard. Locked under the same test as PUBLIC_PATHS.
PUBLIC_PATH_PREFIXES = (
    # The same-host diagnostic lane. A prefix rather than exact paths
    # because /api/internal/diag/commission-trace/{node_mac} carries a path
    # parameter and therefore has no fixed string to allowlist.
    #
    # The exemption is only safe because routers/internal/diag.py declares
    # require_loopback on the router, so every route under this prefix is
    # source-guarded by construction; Caddy Route 3 also 403s /api/internal/*
    # at the edge. Reached by the management sidecar's heartbeat and by
    # break-glass SSH shells, neither of which can hold a session.
    "/api/internal/diag/",
)


def is_public_path(path: str) -> bool:
    """True when *path* bypasses ``AuthMiddleware``.

    Exact membership first, then the prefix set. Kept next to the constants so
    the middleware cannot accidentally check one and not the other.
    """
    return path in PUBLIC_PATHS or path.startswith(PUBLIC_PATH_PREFIXES)
