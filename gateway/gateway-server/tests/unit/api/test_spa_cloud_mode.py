# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The SPA shell must not enter framed mode on a forged header.

index.html is templated with cloud_mode / cloud_user / cloud_gateway_id, which
gateway-web reads to decide it is running inside the cloud iframe (hides the
theme toggle, among others). Those values come from X-Cloud-User and
X-Gateway-ID, so they need the same trusted-origin guard the auth path uses —
otherwise any host that can reach the gateway can render a dashboard in tunnel chrome whose every
API call then 401s.

This grants no privilege; it keeps the shell consistent with the auth decision.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from src.api.peer import is_trusted_cloud_origin
from src.app import _extract_cloud_context

pytestmark = pytest.mark.unit

_CLOUD_IP = "192.0.2.10"
_OTHER_HOST_IP = "198.51.100.7"
_HEADERS = {"X-Cloud-User": "op@example.com", "X-Gateway-ID": "gw-1"}


def _request(client_host: str | None, headers: dict[str, str]) -> Any:
    req = MagicMock()
    req.headers = headers
    req.client = None if client_host is None else MagicMock(host=client_host)
    return req


def _extract(
    client_host: str | None,
    headers: dict[str, str],
    *,
    dev_disable_auth: bool = False,
) -> tuple[str, str]:
    settings = MagicMock()
    settings.DEV_DISABLE_AUTH = dev_disable_auth
    settings.get_cloud_trusted_origins.return_value = frozenset({_CLOUD_IP})
    with patch("src.app.get_settings", return_value=settings):
        return _extract_cloud_context(_request(client_host, headers))


def test_cloud_origin_yields_cloud_mode() -> None:
    user, gateway_id = _extract(_CLOUD_IP, _HEADERS)
    assert user == "op@example.com"
    assert gateway_id == "gw-1"


def test_other_host_does_not_yield_cloud_mode() -> None:
    assert _extract(_OTHER_HOST_IP, _HEADERS) == ("", "")


def test_loopback_does_not_yield_cloud_mode() -> None:
    assert _extract("127.0.0.1", _HEADERS) == ("", "")


def test_no_headers_from_cloud_is_not_cloud_mode() -> None:
    assert _extract(_CLOUD_IP, {}) == ("", "")


def test_dev_bypass_allows_the_local_cloud_frontend_proxy() -> None:
    """A cloud console's dev proxy injects X-Cloud-User and targets a local
    gateway-server, so its peer is loopback. Under DEV_DISABLE_AUTH that must
    still render cloud chrome — AuthMiddleware already grants admin there, so
    no privilege is added, and the flag is false in production."""
    user, gateway_id = _extract("127.0.0.1", _HEADERS, dev_disable_auth=True)
    assert user == "op@example.com"
    assert gateway_id == "gw-1"


def test_dev_bypass_is_off_in_production_config() -> None:
    """Same request, production flag: no cloud chrome."""
    assert _extract("127.0.0.1", _HEADERS, dev_disable_auth=False) == ("", "")


def test_primitive_is_shared_with_the_auth_path() -> None:
    """Both consumers must agree on what 'the cloud' means."""
    cloud = frozenset({_CLOUD_IP})
    assert is_trusted_cloud_origin(_request(_CLOUD_IP, {}), cloud) is True
    assert is_trusted_cloud_origin(_request(_OTHER_HOST_IP, {}), cloud) is False
