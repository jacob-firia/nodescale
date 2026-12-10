# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for MockNetManager.send_fleet_command pass-through."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.simulation.manager import MockNetManager

pytestmark = pytest.mark.unit


class TestSendFleetCommand:
    async def test_delegates_to_network(self) -> None:
        manager = MockNetManager()
        network = MagicMock()
        network.send_fleet_command = AsyncMock(
            return_value={"success": True, "command": "fleet_offline", "affected": 5}
        )
        manager._network = network

        result = await manager.send_fleet_command("fleet_offline", {"auto_restore_after_seconds": 2})

        network.send_fleet_command.assert_awaited_once_with("fleet_offline", {"auto_restore_after_seconds": 2})
        assert result["affected"] == 5

    async def test_defaults_args_to_empty_dict(self) -> None:
        manager = MockNetManager()
        network = MagicMock()
        network.send_fleet_command = AsyncMock(return_value={"success": True})
        manager._network = network

        await manager.send_fleet_command("fleet_online")

        network.send_fleet_command.assert_awaited_once_with("fleet_online", {})

    async def test_raises_runtime_error_when_not_running(self) -> None:
        manager = MockNetManager()  # no network attached
        with pytest.raises(RuntimeError, match="not running"):
            await manager.send_fleet_command("fleet_offline", {})
