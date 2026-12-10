# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Socket-level guard for the cloud-auth trust boundary.

Every other test tier drives the app through TestClient or ASGITransport,
neither of which runs uvicorn's middleware. That matters because the entire
trust boundary is produced by uvicorn's ProxyHeadersMiddleware: it rewrites
scope["client"] from X-Forwarded-For, but only when the socket peer is itself
trusted (forwarded_allow_ips, default "127.0.0.1" = Caddy), and it resolves the
chain right-to-left so the hop Caddy appends wins over anything the caller sent.

That combination is what makes request.client.host the true origin. No unit
test can cover it, because it happens below the ASGI app. So this test boots a
real uvicorn on an ephemeral loopback port and asserts the property end-to-end,
including the case the guard exists for: a request arriving *through Caddy*
from a non-cloud host must not authenticate.

Deliberately slow (~1s) relative to a unit test; that is the price of covering
the transport.
"""

from __future__ import annotations

import json
import socket
import threading
import time
import urllib.request
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, patch

import pytest
import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from src.api.middleware.auth import check_cloud_auth
from src.core.auth.roles import Role

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.integration

_EMAIL = "operator@example.com"
_CLOUD_IP = "192.0.2.10"
_OTHER_HOST_IP = "198.51.100.7"


@pytest.fixture(autouse=True)
def _trusted_origins() -> Iterator[None]:
    """Pin the allowlist to the cloud proxy for every test in this module."""
    settings = MagicMock()
    settings.get_cloud_trusted_origins.return_value = frozenset({_CLOUD_IP})
    settings.cloud_user_role.return_value = Role.OWNER
    with patch("src.api.middleware.auth.get_settings", return_value=settings):
        yield


async def _whoami(request: Any) -> JSONResponse:
    user = check_cloud_auth(request)
    return JSONResponse(
        {
            "peer": request.client.host if request.client else None,
            "authenticated": user is not None,
            "is_admin": bool(user and user["is_admin"]),
        }
    )


_app = Starlette(routes=[Route("/whoami", _whoami)])


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = int(s.getsockname()[1])
    s.close()
    return port


class _Server:
    """Runs uvicorn on a background thread for the duration of a test.

    The client connects over loopback, so this stands in for Caddy: the socket
    peer is 127.0.0.1 and X-Forwarded-For carries the real origin, exactly as
    on the device.
    """

    def __init__(self, **kwargs: Any) -> None:
        self.port = _free_port()
        config = uvicorn.Config(_app, host="127.0.0.1", port=self.port, log_level="error", **kwargs)
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)

    def __enter__(self) -> _Server:
        self._thread.start()
        deadline = time.monotonic() + 10
        while not self._server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("uvicorn did not start within 10s")
            time.sleep(0.02)
        return self

    def __exit__(self, *exc: Any) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10)

    def get(self, path: str, headers: dict[str, str]) -> dict[str, Any]:
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", headers=headers)
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
            return dict(json.loads(resp.read()))


def test_cloud_proxy_through_caddy_authenticates() -> None:
    """The real path: Caddy on loopback forwarding the cloud's origin.

    If this fails the cloud proxy is broken — an operator tunnelled in from
    the cloud gets 401 on every request. Check proxy_headers in main.py.
    """
    with _Server(proxy_headers=True) as server:
        body = server.get("/whoami", {"X-Cloud-User": _EMAIL, "X-Forwarded-For": _CLOUD_IP})

    assert body["peer"] == _CLOUD_IP, "uvicorn did not resolve the forwarded origin"
    assert body["authenticated"] is True
    assert body["is_admin"] is True


def test_other_host_through_caddy_is_rejected() -> None:
    """The forgery the guard closes.

    Any host that can reach Caddy:8000 can send X-Cloud-User. The socket
    peer is Caddy either way, so only the forwarded origin distinguishes it
    from the cloud — and it must not authenticate.
    """
    with _Server(proxy_headers=True) as server:
        body = server.get("/whoami", {"X-Cloud-User": _EMAIL, "X-Forwarded-For": _OTHER_HOST_IP})

    assert body["peer"] == _OTHER_HOST_IP
    assert body["authenticated"] is False


def test_forged_leading_forwarded_for_entry_is_shadowed() -> None:
    """An attacker prepending the cloud's IP does not become the cloud.

    Caddy appends its observed {remote_host} to whatever chain arrived, and
    uvicorn resolves right-to-left, so the appended hop wins. Verified against
    a live gateway before this test was written.
    """
    with _Server(proxy_headers=True) as server:
        body = server.get(
            "/whoami",
            {"X-Cloud-User": _EMAIL, "X-Forwarded-For": f"{_CLOUD_IP}, {_OTHER_HOST_IP}"},
        )

    assert body["peer"] == _OTHER_HOST_IP, "uvicorn trusted the caller-supplied leading hop"
    assert body["authenticated"] is False


def test_disabling_proxy_headers_would_defeat_the_guard() -> None:
    """Documents why proxy_headers must stay ON, and detects a uvicorn upgrade
    that changes the semantics we depend on.

    With it off, every request through Caddy reports 127.0.0.1 regardless of
    who sent it: the legitimate cloud request stops authenticating, and origin
    information needed to reject anyone else is gone.
    """
    with _Server(proxy_headers=False) as server:
        body = server.get("/whoami", {"X-Cloud-User": _EMAIL, "X-Forwarded-For": _CLOUD_IP})

    assert body["peer"] == "127.0.0.1"
    assert body["authenticated"] is False
