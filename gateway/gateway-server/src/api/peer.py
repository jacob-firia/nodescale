# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Who is on the other end of a request.

``request.client.host`` is the one origin signal on this server that a remote
caller cannot forge, and that property is not accidental — it is produced by
uvicorn's ``ProxyHeadersMiddleware`` running with its default
``forwarded_allow_ips="127.0.0.1"``. Three paths reach this server, and the
middleware handles each correctly:

* **Via Caddy** (``:8000`` → ``127.0.0.1:8080``, how the cloud proxy arrives).
  The socket peer is Caddy, which *is* in ``trusted_hosts``, so the middleware
  rewrites ``scope["client"]`` from ``X-Forwarded-For``. It picks the entry via
  ``get_trusted_client_host``, which scans the chain **in reverse** and returns
  the right-most untrusted hop. Caddy appends its own observed ``{remote_host}``
  last, so a client-supplied ``X-Forwarded-For: 9.9.9.9`` is shadowed by the
  real origin rather than believed. Measured against a live gateway: the forged
  left-most entry did not survive.

* **Over HTTPS** (``:8443`` → ``:8000`` → ``127.0.0.1:8080``). The HTTPS site
  sets ``X-Forwarded-For`` to the client's address, dropping any the client
  sent, and forwards to the ``:8000`` site on the loopback. The Caddyfile's
  global ``trusted_proxies`` names the loopback, so that site keeps the chain
  and appends ``127.0.0.1``: ``X-Forwarded-For: <client>, 127.0.0.1``.
  Scanning in reverse skips the trusted ``127.0.0.1`` and lands on the client.
  Without that line Caddy would replace the chain with ``127.0.0.1`` alone,
  every hop would be trusted, and uvicorn would leave no client address at
  all, so every HTTPS caller would share one.

* **Direct to ``:8080``** (on the loopback by default, and reachable off the
  host when ``API_HOST`` names another address).
  The socket peer is the caller, which is *not* in ``trusted_hosts``, so the
  middleware leaves ``scope["client"]`` alone and the real socket peer stands.
  Proxy headers sent on this path are ignored outright.

So on every path ``request.client.host`` is the true origin. **Turning
``proxy_headers`` off would break this, not harden it**: the Caddy path would
collapse to ``127.0.0.1`` for every caller, and this module could no longer tell
the cloud apart from any other host that can reach the gateway. ``src/cli/serve/run.py`` keeps it
enabled on purpose and ``tests/unit/cli/test_serve.py`` guards that.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import Request

#: Peer addresses that mean "this connection originated on the gateway host".
#: The ``::ffff:`` form is how a dual-stack socket reports an IPv4 peer.
#:
#: Consumed only by ``dependencies/internal_deps.require_loopback``, which pairs
#: it with an ``X-Forwarded-For`` rejection. That pairing *is* the guard, so
#: there is deliberately no ``is_loopback_peer(request)`` helper here — it would
#: read as the whole test while being only half of it. Two ways they diverge:
#:
#: 1. ``X-Forwarded-For: ::1`` from a same-host caller. The socket peer is
#:    ``127.0.0.1``, so ``ProxyHeadersMiddleware`` rewrites ``scope["client"]``
#:    to the right-most host not in ``forwarded_allow_ips`` — and ``::1`` is not
#:    in that set (it holds only ``127.0.0.1``) though it *is* in this one. A
#:    peer check therefore sees loopback and admits. Measured on a gateway:
#:    peer-only would return 200, the XFF rejection returns 403.
#: 2. If ``proxy_headers`` were ever disabled, every Caddy-forwarded request
#:    would present as ``127.0.0.1`` and a peer check would admit all of them.
#:    Easy to do by accident.
#:
#: So the XFF half is what keeps this router's safety independent of a uvicorn
#: setting owned by an unrelated concern.
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "::ffff:127.0.0.1"})


def peer_host(request: Request) -> str | None:
    """Return the request's true origin address, or None if unknown.

    Fails closed: a request carrying no ``client`` information has no origin.
    """
    client = request.client
    if client is None:
        return None
    return client.host


def is_trusted_cloud_origin(request: Request, trusted_origins: frozenset[str]) -> bool:
    """Return True when this request came from an allowlisted cloud proxy.

    Args:
        request: Incoming request.
        trusted_origins: Allowlisted origin addresses, from
            ``Settings.get_cloud_trusted_origins()``. Empty ⇒ nothing trusted.

    Returns:
        True only when the request's true origin is allowlisted. Headers are
        deliberately not consulted — only the value described in the module
        docstring.
    """
    if not trusted_origins:
        return False
    return peer_host(request) in trusted_origins
