# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the wsbrd border-router control client."""

from unittest.mock import AsyncMock, MagicMock, patch

from src.mesh.border_router.wsbrd_dbus import DBusBorderRouterControlClient, WsbrdBus
from src.mesh.border_router_control import MockBorderRouterControlClient


class TestMockBorderRouterControlClient:
    async def test_increment_pan_version_reports_success_and_counts(self) -> None:
        client = MockBorderRouterControlClient()
        result = await client.increment_pan_version()
        assert result["status"] == "success"
        assert client.pan_version_increments == 1

    async def test_increment_rpl_dodag_version_reports_success_and_counts(self) -> None:
        client = MockBorderRouterControlClient()
        result = await client.increment_rpl_dodag_version()
        assert result["status"] == "success"
        assert client.rpl_dodag_version_increments == 1


class TestDBusBorderRouterControlClient:
    async def test_increment_pan_version_calls_ie_custom_insert_with_empty_arrays(self) -> None:
        iface = MagicMock()
        iface.call_ie_custom_insert = AsyncMock()
        client = DBusBorderRouterControlClient(WsbrdBus())

        with patch.object(client, "_iface", AsyncMock(return_value=iface)):
            result = await client.increment_pan_version()

        assert result["status"] == "success"
        # Standard IE slot (1, 0x49) with empty content and empty frame list.
        iface.call_ie_custom_insert.assert_awaited_once_with(1, 0x49, [], [])

    async def test_increment_rpl_dodag_version_calls_dbus_method(self) -> None:
        iface = MagicMock()
        iface.call_increment_rpl_dodag_version_number = AsyncMock()
        client = DBusBorderRouterControlClient(WsbrdBus())

        with patch.object(client, "_iface", AsyncMock(return_value=iface)):
            result = await client.increment_rpl_dodag_version()

        assert result["status"] == "success"
        iface.call_increment_rpl_dodag_version_number.assert_awaited_once_with()

    async def test_pan_version_failure_is_surfaced_not_raised(self) -> None:
        client = DBusBorderRouterControlClient(WsbrdBus())
        with patch.object(client, "_iface", AsyncMock(side_effect=RuntimeError("no bus"))):
            result = await client.increment_pan_version()
        assert result["status"] == "failed"
        assert "no bus" in result["message"]

    async def test_rpl_dodag_failure_is_surfaced_not_raised(self) -> None:
        client = DBusBorderRouterControlClient(WsbrdBus())
        with patch.object(client, "_iface", AsyncMock(side_effect=RuntimeError("denied"))):
            result = await client.increment_rpl_dodag_version()
        assert result["status"] == "failed"
        assert "denied" in result["message"]
