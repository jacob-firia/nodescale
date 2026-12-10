# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for border-router control use cases (pure delegation)."""

from unittest.mock import AsyncMock

from src.core.gateway.use_cases.commands.border_router_control import (
    increment_pan_version_command,
    increment_rpl_dodag_version_command,
)


async def test_increment_pan_version_command_delegates_and_returns_result() -> None:
    adapter = AsyncMock()
    adapter.increment_pan_version.return_value = {"status": "success", "message": "ok"}

    result = await increment_pan_version_command(adapter)

    adapter.increment_pan_version.assert_awaited_once_with()
    assert result == {"status": "success", "message": "ok"}


async def test_increment_rpl_dodag_version_command_delegates_and_returns_result() -> None:
    adapter = AsyncMock()
    adapter.increment_rpl_dodag_version.return_value = {"status": "success", "message": "ok"}

    result = await increment_rpl_dodag_version_command(adapter)

    adapter.increment_rpl_dodag_version.assert_awaited_once_with()
    assert result == {"status": "success", "message": "ok"}
