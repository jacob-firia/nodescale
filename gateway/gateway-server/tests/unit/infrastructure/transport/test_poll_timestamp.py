# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Each mesh records when its last poll cycle ended, and its report carries it."""

import contextlib
import time
from unittest.mock import MagicMock

import pytest

from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import DEFAULT_MESH_ID


@pytest.mark.unit
class TestLastPollTimestamp:
    """Verify each mesh tracks when its last poll cycle completed."""

    def test_initial_value_is_none(self) -> None:
        """Last poll timestamp should be None before any polling."""
        rpc = MagicMock()
        udp_rpc = MagicMock()
        udp_rpc.register_handler = MagicMock()
        gw = MeshGateway(rpc, udp_rpc)
        assert gw.mesh_report(DEFAULT_MESH_ID, None).last_cycle_at is None

    @pytest.mark.asyncio
    async def test_timestamp_updated_after_poll_cycle(self) -> None:
        """After a poll cycle completes, the mesh's last cycle time is set."""
        rpc = MagicMock()
        udp_rpc = MagicMock()
        udp_rpc.register_handler = MagicMock()
        gw = MeshGateway(rpc, udp_rpc)

        # No registered nodes — loop body still runs and should set timestamp
        gw.update_config({"polling_interval": 0.01})  # Near-instant sleep for test

        before = time.time()

        # Run one iteration by breaking after first cycle
        import asyncio

        async def run_one_cycle() -> None:
            """Run poll loop but cancel after one cycle."""
            task = asyncio.create_task(gw.poll_nodes_periodically())
            await asyncio.sleep(0.05)
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

        await run_one_cycle()
        after = time.time()

        last_cycle_at = gw.mesh_report(DEFAULT_MESH_ID, None).last_cycle_at
        assert last_cycle_at is not None
        assert before <= last_cycle_at <= after
        assert gw.sweeps[DEFAULT_MESH_ID].last_poll_cycle_time == last_cycle_at
