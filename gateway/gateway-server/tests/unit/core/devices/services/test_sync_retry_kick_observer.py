# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for SyncRetryKickObserver — the rejoin half of the retry kick.

A device that reboots announces itself with a registration datagram. That
arrives well before the gateway's own online/offline bookkeeping notices
anything, and a device that just rebooted is the one most likely to be missing
writes — so the rejoin path has to restart the retry ladder itself rather than
wait for the status transition.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.devices.use_cases.services.sync_retry_kick_observer import (
    SyncRetryKickObserver,
)


@pytest.mark.unit
class TestSyncRetryKickObserver:
    @pytest.mark.asyncio
    async def test_kicks_the_devices_sync_manager(self) -> None:
        psm = MagicMock()
        psm.kick_retries.return_value = 2
        commands = MagicMock()
        commands.get_existing_sync_manager.return_value = psm

        await SyncRetryKickObserver(commands).on_rejoin("AA:BB")

        commands.get_existing_sync_manager.assert_called_once_with("AA:BB")
        psm.kick_retries.assert_called_once()
        assert psm.kick_retries.call_args.kwargs["reason"]

    @pytest.mark.asyncio
    async def test_untracked_device_is_a_quiet_no_op(self) -> None:
        """Most rejoins are for devices nobody has ever written to."""
        commands = MagicMock()
        commands.get_existing_sync_manager.return_value = None

        await SyncRetryKickObserver(commands).on_rejoin("AA:BB")  # must not raise

    @pytest.mark.asyncio
    async def test_a_failing_kick_never_escapes_the_observer(self) -> None:
        """RejoinDispatcher gathers subscribers with return_exceptions, but a
        subscriber that throws still loses its own work — and this one runs
        beside the fget observer, whose job must not be affected."""
        psm = MagicMock()
        psm.kick_retries.side_effect = RuntimeError("boom")
        commands = MagicMock()
        commands.get_existing_sync_manager.return_value = psm

        await SyncRetryKickObserver(commands).on_rejoin("AA:BB")  # must not raise

    @pytest.mark.asyncio
    async def test_a_failing_lookup_never_escapes_the_observer(self) -> None:
        commands = MagicMock()
        commands.get_existing_sync_manager.side_effect = RuntimeError("boom")

        await SyncRetryKickObserver(commands).on_rejoin("AA:BB")  # must not raise

    @pytest.mark.asyncio
    async def test_matches_the_rejoin_subscriber_interface(self) -> None:
        """RejoinDispatcher awaits obs.on_rejoin(device_id) duck-typed, so the
        signature is the only contract there is."""
        commands = MagicMock()
        commands.get_existing_sync_manager.return_value = None
        obs = SyncRetryKickObserver(commands)

        # Exactly how the dispatcher calls it.
        gathered = AsyncMock()
        gathered.side_effect = obs.on_rejoin
        await gathered("AA:BB")
