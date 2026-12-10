# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The production poll loop closes the performance monitor's windows.

Polling runs a loop per mesh (``_poll_mesh_periodically`` calls
``poll_mesh_once``), and that loop must close the windows, not only
``poll_all_once``, which dev endpoints and tests drive. If no window closed on a
gateway, the multicast guardrails, the mesh trends and the mesh stats would all
read nothing.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import DEFAULT_MESH_ID

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_a_meshes_own_cycle_closes_a_due_window() -> None:
    monitor = MagicMock()
    monitor.should_write_stats.return_value = True
    gw = MeshGateway(rpc=MagicMock(), udp_rpc=MagicMock(), performance_monitor=monitor)

    await gw.poll_mesh_once(gw.sweeps[DEFAULT_MESH_ID])

    monitor.write_stats.assert_called_once_with()


@pytest.mark.asyncio
async def test_a_window_not_yet_due_is_left_open() -> None:
    monitor = MagicMock()
    monitor.should_write_stats.return_value = False
    gw = MeshGateway(rpc=MagicMock(), udp_rpc=MagicMock(), performance_monitor=monitor)

    await gw.poll_mesh_once(gw.sweeps[DEFAULT_MESH_ID])

    monitor.write_stats.assert_not_called()
