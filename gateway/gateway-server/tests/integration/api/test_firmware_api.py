# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration tests for firmware API endpoints."""

from typing import Any
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests._signed_in import sign_in


@pytest.fixture
def mock_app() -> Any:
    """Create FastAPI app with mocked dependencies."""
    from src.api.dependencies import get_current_user
    from src.api.routers import firmware_router as router

    app = sign_in(FastAPI())
    app.include_router(router)
    # Every firmware route declares a role; a viewer may read the library.
    app.dependency_overrides[get_current_user] = lambda: {"username": "viewer", "role": "viewer"}

    # Mock firmware provider
    mock_provider = Mock()
    mock_provider.get_available_versions.side_effect = lambda p: {
        "main": ["1.0", "1.1"],
        "coproc": ["0.3"],
    }.get(p, [])
    mock_provider.get_firmware_path.return_value = None
    mock_provider.get_firmware_size.return_value = None
    mock_provider.get_firmware_mtime.return_value = None

    app.state.firmware_provider = mock_provider

    return app


class TestFirmwareAvailableAPI:
    """Tests for GET /firmware/available endpoint."""

    def test_get_available_firmware(self, mock_app: Any) -> None:
        """Test listing available firmware."""
        client = TestClient(mock_app)
        response = client.get("/api/v1/firmware/available")

        assert response.status_code == 200
        data = response.json()["data"]
        assert "firmware" in data
        # Should contain main 1.0, main 1.1, coproc 0.3
        assert len(data["firmware"]) == 3
