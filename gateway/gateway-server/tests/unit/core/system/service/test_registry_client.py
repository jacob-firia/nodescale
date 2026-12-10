# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for RegistryClient (HTTP proxy to updater)."""

import json
from email.message import Message
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import pytest

from src.infrastructure.providers.system.registry_client import RegistryClient


@pytest.mark.unit
class TestRegistryClient:
    """Tests for RegistryClient.list_tags() via updater proxy."""

    def test_list_tags_success(self) -> None:
        """Returns tags from updater response."""
        client = RegistryClient(updater_url="http://localhost:8080", token="test-token")
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({"tags": ["0.1.8", "0.2.0", "latest"]}).encode()
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)

        with patch(
            "src.infrastructure.providers.system.registry_client.urlopen",
            return_value=mock_resp,
        ):
            tags = client.list_tags()

        assert tags == ["0.1.8", "0.2.0", "latest"]

    def test_list_tags_sends_bearer_token(self) -> None:
        """Token is sent as Authorization: Bearer header."""
        client = RegistryClient(updater_url="http://localhost:8080", token="my-secret")
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({"tags": []}).encode()
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)

        with patch(
            "src.infrastructure.providers.system.registry_client.urlopen",
            return_value=mock_resp,
        ) as mock_urlopen:
            client.list_tags()

        req = mock_urlopen.call_args[0][0]
        assert req.get_header("Authorization") == "Bearer my-secret"

    def test_list_tags_http_error_returns_empty(self) -> None:
        """HTTP error returns empty list (non-fatal)."""
        client = RegistryClient(updater_url="http://localhost:8080")

        with patch(
            "src.infrastructure.providers.system.registry_client.urlopen",
            side_effect=HTTPError(url="", code=502, msg="bad gateway", hdrs=Message(), fp=None),
        ):
            tags = client.list_tags()

        assert tags == []

    def test_list_tags_connection_error_returns_empty(self) -> None:
        """Connection failure returns empty list (non-fatal)."""
        client = RegistryClient(updater_url="http://localhost:8080")

        with patch(
            "src.infrastructure.providers.system.registry_client.urlopen",
            side_effect=ConnectionRefusedError("refused"),
        ):
            tags = client.list_tags()

        assert tags == []

    def test_list_tags_caches_result(self) -> None:
        """Second call within TTL returns cached result."""
        client = RegistryClient(updater_url="http://localhost:8080", cache_ttl=300)
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({"tags": ["0.2.0"]}).encode()
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)

        with patch(
            "src.infrastructure.providers.system.registry_client.urlopen",
            return_value=mock_resp,
        ) as mock_urlopen:
            first = client.list_tags()
            second = client.list_tags()

        assert first == ["0.2.0"]
        assert second == ["0.2.0"]
        assert mock_urlopen.call_count == 1  # Only one HTTP call

    def test_list_tags_cache_expires(self) -> None:
        """After TTL expires, a fresh HTTP call is made."""
        client = RegistryClient(updater_url="http://localhost:8080", cache_ttl=300)
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({"tags": ["0.2.0"]}).encode()
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)

        with (
            patch(
                "src.infrastructure.providers.system.registry_client.urlopen",
                return_value=mock_resp,
            ) as mock_urlopen,
            patch("src.infrastructure.providers.system.registry_client.time") as mock_time,
        ):
            mock_time.time.side_effect = [0, 0, 400, 400]
            client.list_tags()
            client.list_tags()

        assert mock_urlopen.call_count == 2

    def test_list_tags_no_token(self) -> None:
        """When no token is set, no Authorization header is sent."""
        client = RegistryClient(updater_url="http://localhost:8080", token=None)
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({"tags": []}).encode()
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)

        with patch(
            "src.infrastructure.providers.system.registry_client.urlopen",
            return_value=mock_resp,
        ) as mock_urlopen:
            client.list_tags()

        req = mock_urlopen.call_args[0][0]
        assert req.get_header("Authorization") is None
