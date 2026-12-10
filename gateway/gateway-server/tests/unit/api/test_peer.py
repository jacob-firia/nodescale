# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the shared request-origin primitives.

Both functions read only ``request.client`` — the origin uvicorn resolved —
and deliberately ignore every header. Header-derived client IPs (X-Real-IP,
X-Forwarded-For) are caller-controlled on the direct ``:8080`` path and must
never reach these decisions. See ``src/api/peer.py`` for why
``request.client.host`` is nonetheless the true origin on both paths.

``LOOPBACK_HOSTS`` is exercised through its only consumer,
``require_loopback`` (``tests/unit/api/dependencies/test_require_loopback.py``),
because a loopback peer alone is not a same-host proof — that guard's
``X-Forwarded-For`` rejection is half of it, and testing the set in isolation
here would imply otherwise.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.api.peer import is_trusted_cloud_origin, peer_host

pytestmark = pytest.mark.unit

CLOUD = frozenset({"192.0.2.10"})


def _request(client_host: str | None, headers: dict[str, str] | None = None) -> Any:
    req = MagicMock()
    req.headers = headers or {}
    req.client = None if client_host is None else MagicMock(host=client_host)
    return req


# ── peer_host ────────────────────────────────────────────────────────────────


def test_peer_host_returns_the_origin() -> None:
    assert peer_host(_request("192.0.2.10")) == "192.0.2.10"


def test_peer_host_is_none_without_client() -> None:
    assert peer_host(_request(None)) is None


# ── is_trusted_cloud_origin (X-Cloud-User guard) ─────────────────────────────


def test_cloud_proxy_origin_is_trusted() -> None:
    assert is_trusted_cloud_origin(_request("192.0.2.10"), CLOUD) is True


def test_other_host_is_not_trusted() -> None:
    """The threat model: any other host that can reach the gateway's port."""
    assert is_trusted_cloud_origin(_request("198.51.100.7"), CLOUD) is False


def test_loopback_is_not_trusted_by_default() -> None:
    """Loopback must NOT be a cloud origin.

    Caddy's forward_auth on /cloud-config* re-issues the caller's headers to
    this server; trusting loopback would let a tunnel-reachable client mint a
    cloud identity against the admin sidecar gate.
    """
    assert is_trusted_cloud_origin(_request("127.0.0.1"), CLOUD) is False


def test_empty_allowlist_trusts_nobody() -> None:
    """Fails closed when API_CLOUD_TRUSTED_ORIGINS is unset."""
    assert is_trusted_cloud_origin(_request("192.0.2.10"), frozenset()) is False


def test_missing_client_is_not_trusted() -> None:
    assert is_trusted_cloud_origin(_request(None), CLOUD) is False


def test_forged_headers_cannot_manufacture_a_trusted_origin() -> None:
    """The whole point: headers are ignored.

    On the direct :8080 path uvicorn leaves request.client alone, so these
    headers are exactly what an attacker would send to impersonate the cloud.
    """
    forged = {
        "X-Real-IP": "192.0.2.10",
        "X-Forwarded-For": "192.0.2.10",
        "Host": "cloud.example.com",
    }
    assert is_trusted_cloud_origin(_request("198.51.100.7", forged), CLOUD) is False
