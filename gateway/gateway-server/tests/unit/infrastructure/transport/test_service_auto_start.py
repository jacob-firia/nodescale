# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit test for MESH_AUTO_START_LOOPS gating in MeshService."""

import os
from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.infrastructure.config.settings import reset_settings


@pytest.fixture(autouse=True)
def _clean_settings() -> Generator[Any, None, None]:
    """Reset settings before/after each test."""
    reset_settings()
    yield
    os.environ.pop("MESH_AUTO_START_LOOPS", None)
    reset_settings()


@pytest.mark.unit
class TestMeshServiceAutoStartLoops:
    """MeshService.start() respects MESH_AUTO_START_LOOPS setting."""

    @pytest.mark.asyncio
    async def test_background_tasks_created_when_true(self) -> None:
        """With MESH_AUTO_START_LOOPS=true (default), background tasks are created."""
        import src.mesh.service as svc_module

        os.environ["MESH_AUTO_START_LOOPS"] = "true"
        reset_settings()

        mock_coap = AsyncMock()
        mock_coap.create_server = AsyncMock(return_value=mock_coap)
        mock_coap.traffic_logger = None

        mock_udp = AsyncMock()
        mock_udp.create_server = AsyncMock(return_value=mock_udp)

        with (
            patch.object(svc_module, "coap_transport", lambda: mock_coap),
            patch.object(svc_module, "udp6_transport", lambda: mock_udp),
            patch.object(svc_module, "MeshGateway") as mock_gw_cls,
            patch.object(svc_module, "create_supervised_task") as mock_create_task,
        ):
            from src.mesh.gateway import MeshGateway

            mock_gw = MagicMock()
            # The real roster of loops, over a gateway whose loops are mocks.
            mock_gw.background_loops.side_effect = lambda: MeshGateway.background_loops(mock_gw)
            mock_gw_cls.return_value = mock_gw

            svc = svc_module.MeshService()
            await svc.start()

            # Five supervised tasks: advertise, poll, expedited-poll,
            # udp6-watchdog, recvq-watchdog. The TX-wedge detector is a sixth
            # but only when a topology client exists (D-Bus available), which
            # it does not under this mock wiring.
            assert mock_create_task.call_count == 5
            task_names = {call.kwargs["name"] for call in mock_create_task.call_args_list}
            assert task_names == {
                "mesh-advertise",
                "mesh-poll",
                "mesh-expedited-poll",
                "mesh-udp6-watchdog",
                "mesh-recvq-watchdog",
            }

    @pytest.mark.asyncio
    async def test_background_tasks_skipped_when_false(self) -> None:
        """With MESH_AUTO_START_LOOPS=false, no background tasks are created."""
        import src.mesh.service as svc_module

        os.environ["MESH_AUTO_START_LOOPS"] = "false"
        reset_settings()

        mock_coap = AsyncMock()
        mock_coap.create_server = AsyncMock(return_value=mock_coap)
        mock_coap.traffic_logger = None

        mock_udp = AsyncMock()
        mock_udp.create_server = AsyncMock(return_value=mock_udp)

        with (
            patch.object(svc_module, "coap_transport", lambda: mock_coap),
            patch.object(svc_module, "udp6_transport", lambda: mock_udp),
            patch.object(svc_module, "MeshGateway") as mock_gw_cls,
            patch.object(svc_module, "create_supervised_task") as mock_create_task,
        ):
            mock_gw = MagicMock()
            mock_gw_cls.return_value = mock_gw

            svc = svc_module.MeshService()
            await svc.start()

            # Gateway is still created
            assert svc._gateway is not None
            # But no background tasks
            assert mock_create_task.call_count == 0
