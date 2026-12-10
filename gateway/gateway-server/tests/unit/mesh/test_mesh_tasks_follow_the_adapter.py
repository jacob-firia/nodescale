# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Each mesh's border-router tasks and timing come from what its adapter declares.

The mesh service starts a TX-wedge detector only on a mesh whose adapter reads
a transmit counter, seeds routed nodes only where the adapter lists them, polls
with the timing the adapter declares, and drops non-EUI-64 registrations only
where the adapter says ids are EUI-64s. A Thread mesh, whose border router has
no transmit counter, runs no detector, and its status says no detector watches
it (``tx_wedged`` is None).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.mesh import service as service_module
from src.mesh.border_router.mock import MockBorderRouterAdapter
from src.mesh.border_router.openthread import OpenThreadBorderRouterAdapter
from src.mesh.border_router.ot_ctl import OtCtlClient
from src.mesh.border_router.radios import Mesh
from src.mesh.border_router.wsbrd import WsbrdBorderRouterAdapter
from src.mesh.service import MeshService

from .border_router.ot_fake import unreachable

if TYPE_CHECKING:
    from src.mesh.border_router.contract import BorderRouterAdapter

pytestmark = pytest.mark.unit


async def _started(adapter: BorderRouterAdapter, monkeypatch: pytest.MonkeyPatch) -> tuple[MeshService, list[str]]:
    """A mesh service over one mesh, started; returns it and the names of the tasks it started."""
    names: list[str] = []

    def record(coro: Any, *, component: str, name: str | None = None) -> Any:
        coro.close()
        names.append(name or "")
        return MagicMock()

    monkeypatch.setattr(service_module, "create_supervised_task", record)
    radio = "2p4ghz" if adapter.capabilities.technology == "thread" else "subghz"
    udp_rpc = MagicMock()
    udp_rpc.register_handler = MagicMock()
    service = MeshService(rpc=MagicMock(), udp_rpc=udp_rpc, meshes=[Mesh(radio=radio, adapter=adapter)])
    await service.start()
    assert service.gateway is not None
    return service, names


def _openthread() -> OpenThreadBorderRouterAdapter:
    return OpenThreadBorderRouterAdapter(ctl=OtCtlClient("fake", connect=unreachable))


def _wsbrd() -> WsbrdBorderRouterAdapter:
    routing = MagicMock()
    routing.get_routed_nodes = AsyncMock(return_value=[])
    routing.get_tx_duration = AsyncMock(return_value=None)
    return WsbrdBorderRouterAdapter(reader=routing)


@pytest.mark.parametrize(
    "adapter",
    [
        pytest.param(lambda: MockBorderRouterAdapter(technology="thread"), id="mock-thread"),
        pytest.param(_openthread, id="openthread"),
    ],
)
async def test_a_thread_mesh_starts_no_tx_wedge_detector(adapter: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    service, names = await _started(adapter(), monkeypatch)
    assert not [name for name in names if name.startswith("mesh-tx-wedge-detector")]
    assert [report.tx_wedged for report in service.mesh_reports()] == [None]


@pytest.mark.parametrize(
    "adapter",
    [pytest.param(MockBorderRouterAdapter, id="mock"), pytest.param(_wsbrd, id="wsbrd")],
)
async def test_a_wisun_mesh_starts_its_tx_wedge_detector(adapter: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    service, names = await _started(adapter(), monkeypatch)
    assert "mesh-tx-wedge-detector-subghz" in names
    assert [report.tx_wedged for report in service.mesh_reports()] == [False]


@pytest.mark.parametrize(
    ("adapter", "seeds"),
    [
        pytest.param(_wsbrd, True, id="wsbrd"),
        pytest.param(MockBorderRouterAdapter, True, id="mock"),
        pytest.param(lambda: MockBorderRouterAdapter(technology="thread"), False, id="mock-thread"),
        pytest.param(_openthread, False, id="openthread"),
    ],
)
async def test_routed_nodes_are_seeded_only_where_the_adapter_lists_them(
    adapter: Any, seeds: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, names = await _started(adapter(), monkeypatch)
    assert any(name.startswith("mesh-routed-node-seed") for name in names) is seeds


@pytest.mark.parametrize(
    "adapter",
    [
        pytest.param(_wsbrd, id="wsbrd"),
        pytest.param(_openthread, id="openthread"),
        pytest.param(MockBorderRouterAdapter, id="mock"),
        pytest.param(lambda: MockBorderRouterAdapter(technology="thread"), id="mock-thread"),
    ],
)
async def test_each_sweep_polls_with_its_adapters_timing_and_id_rule(
    adapter: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = adapter()
    service, _ = await _started(built, monkeypatch)
    assert service.gateway is not None
    (sweep,) = service.gateway.sweeps.values()
    assert sweep.timing is built.capabilities.timing
    assert service.gateway._strict_ids is built.capabilities.ids_are_eui64
