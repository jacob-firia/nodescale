# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for API dependency injection functions.

Tests verify that dependency injection helpers properly extract services
from app.state and handle error cases gracefully.
"""

from unittest.mock import Mock

import pytest

from src.infrastructure.errors import ApiError


def test_dependency_helpers_exist() -> None:
    """Dependency injection module exports required helper functions."""
    from src.api import dependencies as gateway_deps

    assert hasattr(gateway_deps, "get_gateway_service")
    assert callable(gateway_deps.get_gateway_service)

    assert hasattr(gateway_deps, "get_gateway_instance")
    assert callable(gateway_deps.get_gateway_instance)


async def test_gateway_service_dependency_returns_app_state() -> None:
    """get_gateway_service returns gateway_service from app.state."""
    # ARRANGE: Setup mock request
    from src.api.dependencies import get_gateway_service

    request = Mock()
    mock_service = Mock()
    request.app.state.gateway_service = mock_service

    # ACT: Call dependency function
    result = await get_gateway_service(request)

    # ASSERT: Verify correct service returned
    assert result is mock_service


async def test_gateway_instance_dependency_returns_app_state() -> None:
    """get_gateway_instance returns gateway_instance from app.state."""
    # ARRANGE: Setup mock request
    from src.api.dependencies import get_gateway_instance

    request = Mock()
    mock_instance = Mock()
    request.app.state.gateway_instance = mock_instance

    # ACT: Call dependency function
    result = await get_gateway_instance(request)

    # ASSERT: Verify correct instance returned
    assert result is mock_instance


async def test_gateway_service_raises_if_state_missing() -> None:
    """get_gateway_service raises ApiError if state not set."""
    # ARRANGE: Request with no gateway_service in state
    from src.api.dependencies import get_gateway_service

    request = Mock()
    request.app.state = Mock(spec=[])

    # ACT & ASSERT: Verify raises ApiError
    with pytest.raises(ApiError) as exc_info:
        await get_gateway_service(request)

    # Verify it's a 503 (service unavailable)
    assert exc_info.value.status == 503
