# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for src.core.gateway.ports."""

from typing import Any, Optional
from unittest.mock import MagicMock

import pytest

from src.core.gateway.ports import GatewaySettingsRepoPort, RCPManagerPort

# ---------------------------------------------------------------------------
# Minimal conforming stubs
# ---------------------------------------------------------------------------


class _MinimalGatewaySettingsRepo:
    def get(self) -> Optional[Any]:
        return None

    def update(self, **kwargs: Any) -> Any:
        del kwargs
        return object()


class _MinimalRCPManager:
    async def reset_rcp(self) -> dict[str, Any]:
        return {}

    async def reset_rcp_destructive(self) -> dict[str, Any]:
        return {}

    def get_status(self) -> str:
        return ""


# ---------------------------------------------------------------------------
# GatewaySettingsRepoPort
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestGatewaySettingsRepoPort:
    def test_minimal_stub_satisfies_protocol(self) -> None:
        assert isinstance(_MinimalGatewaySettingsRepo(), GatewaySettingsRepoPort)

    def test_non_conforming_object_does_not_satisfy_protocol(self) -> None:
        class _Empty:
            pass

        assert not isinstance(_Empty(), GatewaySettingsRepoPort)

    def test_concrete_repository_satisfies_protocol(self) -> None:
        from src.infrastructure.persistence.repositories.gateway_settings import (
            GatewaySettingsRepository,
        )

        assert isinstance(GatewaySettingsRepository(MagicMock()), GatewaySettingsRepoPort)


# ---------------------------------------------------------------------------
# RCPManagerPort
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRCPManagerPort:
    def test_minimal_stub_satisfies_protocol(self) -> None:
        assert isinstance(_MinimalRCPManager(), RCPManagerPort)

    def test_non_conforming_object_does_not_satisfy_protocol(self) -> None:
        class _Empty:
            pass

        assert not isinstance(_Empty(), RCPManagerPort)

    def test_bare_metal_concrete_satisfies_protocol(self) -> None:
        """RCPManager (bare-metal) satisfies the port — at the class level."""
        from src.infrastructure.rcp import RCPManager

        # We don't construct a real RCPManager (it touches real hardware).
        # Verify class attributes match the protocol surface.
        assert callable(getattr(RCPManager, "reset_rcp", None))
        assert callable(getattr(RCPManager, "get_status", None))

    def test_container_concrete_satisfies_protocol(self) -> None:
        """RCPManagerContainer (Docker) satisfies the port — at the class level."""
        from src.infrastructure.rcp import RCPManagerContainer

        assert callable(getattr(RCPManagerContainer, "reset_rcp", None))
        assert callable(getattr(RCPManagerContainer, "get_status", None))
