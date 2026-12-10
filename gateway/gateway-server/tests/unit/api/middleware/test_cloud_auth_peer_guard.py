# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for cloud-header authentication and its origin guard.

X-Cloud-User is injected by the cloud backend's proxy, which reaches this
server from one known address. Any other origin (any other host that can reach
the port, a host on the LAN) is forging the header and must fall through to
session auth.

The guard compares request.client.host against API_CLOUD_TRUSTED_ORIGINS.
Loopback is deliberately NOT trusted: the cloud is a remote peer, and Caddy's
forward_auth on /cloud-config* re-issues caller headers from loopback.

The cloud says the user's role in X-Cloud-Role (the site role the cloud
computed for that user). It is honoured only with X-Cloud-User and from a
trusted origin; an unknown value is viewer; an absent one is the role
API_CLOUD_USER_ROLE names (viewer unless the gateway is set otherwise) until
API_CLOUD_ROLE_REQUIRED is set, then viewer.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from src.api.middleware.auth import check_cloud_auth
from src.core.auth.roles import Role

pytestmark = pytest.mark.unit

_EMAIL = "operator@example.com"
_CLOUD_IP = "192.0.2.10"
_OTHER_HOST_IP = "198.51.100.7"


def _request(client_host: str | None, headers: dict[str, str]) -> Any:
    req = MagicMock()
    req.headers = headers
    req.client = None if client_host is None else MagicMock(host=client_host)
    return req


def _check(
    client_host: str | None,
    headers: dict[str, str],
    *,
    origins: str = _CLOUD_IP,
    role_required: bool = False,
    absent: str = "viewer",
) -> Any:
    """Run check_cloud_auth with an explicit trusted-origin allowlist."""
    settings = MagicMock()
    settings.get_cloud_trusted_origins.return_value = frozenset(o for o in origins.split(",") if o)
    settings.API_CLOUD_ROLE_REQUIRED = role_required
    settings.cloud_user_role.return_value = Role(absent)
    with patch("src.api.middleware.auth.get_settings", return_value=settings):
        return check_cloud_auth(_request(client_host, headers))


def test_cloud_proxy_origin_with_header_authenticates() -> None:
    user = _check(_CLOUD_IP, {"X-Cloud-User": _EMAIL})
    assert user is not None
    assert user["username"] == _EMAIL
    assert user["auth_source"] == "cloud"


def test_cloud_user_without_a_role_header_is_viewer_by_default() -> None:
    """The gateway decides how far a cloud that sends no role is trusted: the least, by default."""
    user = _check(_CLOUD_IP, {"X-Cloud-User": _EMAIL})
    assert user is not None
    assert user["role"] == "viewer"
    assert user["is_admin"] is False


@pytest.mark.parametrize("absent", ["viewer", "operator", "owner"])
def test_cloud_user_without_a_role_header_holds_the_gateways_cloud_user_role(absent: str) -> None:
    """A product image that sets API_CLOUD_USER_ROLE=owner keeps a pre-roles cloud's full access."""
    user = _check(_CLOUD_IP, {"X-Cloud-User": _EMAIL}, absent=absent)
    assert user is not None
    assert user["role"] == absent
    assert user["is_admin"] is (absent == "owner")


def test_cloud_user_role_defaults_to_viewer() -> None:
    from src.infrastructure.config.settings import Settings

    assert Settings.model_fields["API_CLOUD_USER_ROLE"].default == "viewer"


def test_cloud_user_without_a_role_header_is_viewer_once_roles_are_required() -> None:
    user = _check(_CLOUD_IP, {"X-Cloud-User": _EMAIL}, role_required=True)
    assert user is not None
    assert user["role"] == "viewer"
    assert user["is_admin"] is False


@pytest.mark.parametrize("role", ["owner", "operator", "viewer"])
@pytest.mark.parametrize("role_required", [False, True])
def test_cloud_role_header_gives_that_role(role: str, role_required: bool) -> None:
    user = _check(_CLOUD_IP, {"X-Cloud-User": _EMAIL, "X-Cloud-Role": role}, role_required=role_required)
    assert user is not None
    assert user["role"] == role
    assert user["is_admin"] is (role == "owner")


@pytest.mark.parametrize("value", ["admin", "Owner", " owner", "", "superuser"])
def test_an_unknown_cloud_role_is_viewer(value: str) -> None:
    """Fail closed: a role the gateway cannot read never grants more than looking."""
    user = _check(_CLOUD_IP, {"X-Cloud-User": _EMAIL, "X-Cloud-Role": value})
    assert user is not None
    assert user["role"] == "viewer"
    assert user["is_admin"] is False


def test_a_role_header_alone_authenticates_nobody() -> None:
    assert _check(_CLOUD_IP, {"X-Cloud-Role": "owner"}) is None


def test_a_role_header_from_an_untrusted_peer_is_ignored() -> None:
    assert _check(_OTHER_HOST_IP, {"X-Cloud-User": _EMAIL, "X-Cloud-Role": "owner"}) is None


@pytest.mark.parametrize("host", [_CLOUD_IP, _OTHER_HOST_IP, "192.168.1.50", "127.0.0.1", "::1", None])
def test_with_no_trusted_origin_the_header_is_ignored_from_every_address(host: str | None) -> None:
    """The default: a gateway trusts no cloud until its image or its operator names one."""
    assert _check(host, {"X-Cloud-User": _EMAIL, "X-Cloud-Role": "owner"}, origins="") is None


def test_the_trusted_origin_defaults_to_none() -> None:
    from src.infrastructure.config.settings import Settings

    assert Settings.model_fields["API_CLOUD_TRUSTED_ORIGINS"].default == ""


def test_other_host_is_ignored() -> None:
    """The spoof this guard exists to close.

    Any other host that can reach :8000 or :8080 could forge the header; the
    guard must not let it mint an operator session.
    """
    assert _check(_OTHER_HOST_IP, {"X-Cloud-User": _EMAIL}) is None


def test_lan_peer_with_header_is_ignored() -> None:
    assert _check("192.168.1.50", {"X-Cloud-User": _EMAIL}) is None


def test_loopback_is_not_a_cloud_origin() -> None:
    """Caddy dials 127.0.0.1:8080, so loopback would be a bypass, not a proof."""
    assert _check("127.0.0.1", {"X-Cloud-User": _EMAIL}) is None


def test_forged_forwarded_for_does_not_launder_a_remote_origin() -> None:
    """A caller claiming to come from the cloud proxy is still where it is.

    On the direct :8080 path uvicorn ignores proxy headers entirely, so
    request.client.host remains the real socket peer.
    """
    headers = {
        "X-Cloud-User": _EMAIL,
        "X-Forwarded-For": _CLOUD_IP,
        "X-Real-IP": _CLOUD_IP,
    }
    assert _check(_OTHER_HOST_IP, headers) is None


def test_legitimate_cloud_request_carries_forwarded_for() -> None:
    """Caddy sets XFF on the real path — its presence must NOT be a rejection
    signal (that is require_loopback's rule, for /api/internal/*, not ours)."""
    headers = {"X-Cloud-User": _EMAIL, "X-Forwarded-For": _CLOUD_IP}
    user = _check(_CLOUD_IP, headers, absent="owner")
    assert user is not None
    assert user["username"] == _EMAIL
    assert user["role"] == "owner"


def test_empty_allowlist_fails_closed() -> None:
    """Unset API_CLOUD_TRUSTED_ORIGINS ⇒ the header is inert everywhere."""
    assert _check(_CLOUD_IP, {"X-Cloud-User": _EMAIL}, origins="") is None


def test_multiple_trusted_origins_are_honored() -> None:
    user = _check(_CLOUD_IP, {"X-Cloud-User": _EMAIL}, origins=f"10.0.0.1,{_CLOUD_IP}")
    assert user is not None


def test_no_header_returns_none_even_from_the_cloud() -> None:
    assert _check(_CLOUD_IP, {}) is None


def test_missing_client_returns_none() -> None:
    assert _check(None, {"X-Cloud-User": _EMAIL}) is None
