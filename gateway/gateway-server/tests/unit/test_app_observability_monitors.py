# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Which border routers get the RCP health monitor.

The monitor tails the border-router daemon's log for the fatal radio-fault
lines wsbrd prints (``rcp error NAME``) and records each one to the error
store. Only a daemon that prints that form can feed it: otbr-agent reports
radio trouble differently, so tailing its log would parse nothing while the
monitor retried a log source forever. Each mesh's border router says by its
capabilities which kind it is, and the composition root starts the monitor
only over a mesh whose border router logs radio faults in that form.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from src.app import _init_observability_monitors
from src.infrastructure.tasks.service_registry import ServiceRegistry
from src.mesh.border_router.openthread import OPENTHREAD_CAPABILITIES
from src.mesh.border_router.wsbrd import WSBRD_CAPABILITIES

pytestmark = pytest.mark.unit


class _BorderRouter:
    kind = "stub"

    def __init__(self, capabilities: Any) -> None:
        self.capabilities = capabilities
        self.log_sources_opened = 0

    def create_rcp_log_source(self, *, since_unix_s: int | None = None) -> Any:
        self.log_sources_opened += 1
        return SimpleNamespace()


def _init_meshes(border_routers: list[_BorderRouter], *, mesh_is_mocked: bool = False) -> tuple[Any, ServiceRegistry]:
    services = ServiceRegistry()
    mesh_service = SimpleNamespace(gateway=None)
    rcp_monitor, _fget = _init_observability_monitors(
        error_store=SimpleNamespace(record=lambda *a, **k: None),
        mesh_service=mesh_service,
        services=services,
        meshes=[
            SimpleNamespace(id=f"radio{i}", adapter=border_router) for i, border_router in enumerate(border_routers)
        ],
        mesh_is_mocked=mesh_is_mocked,
    )
    return rcp_monitor, services


def _init(capabilities: Any, *, mesh_is_mocked: bool = False) -> tuple[Any, ServiceRegistry]:
    return _init_meshes([_BorderRouter(capabilities)], mesh_is_mocked=mesh_is_mocked)


def test_wsbrd_gets_the_monitor() -> None:
    rcp_monitor, services = _init(WSBRD_CAPABILITIES)
    assert rcp_monitor is not None
    assert "rcp-health-monitor" in services.started
    assert "rcp-health-monitor" not in services.skipped


def test_openthread_skips_the_monitor() -> None:
    rcp_monitor, services = _init(OPENTHREAD_CAPABILITIES)
    assert rcp_monitor is None
    assert "rcp-health-monitor" in services.skipped
    assert "rcp-health-monitor" not in services.started


def test_a_mocked_mesh_skips_the_monitor_whatever_the_border_router() -> None:
    rcp_monitor, services = _init(WSBRD_CAPABILITIES, mesh_is_mocked=True)
    assert rcp_monitor is None
    assert services.skipped == ["rcp-health-monitor"]


def test_with_two_meshes_it_tails_the_one_that_logs_radio_faults() -> None:
    thread, wisun = _BorderRouter(OPENTHREAD_CAPABILITIES), _BorderRouter(WSBRD_CAPABILITIES)
    rcp_monitor, services = _init_meshes([thread, wisun])
    assert rcp_monitor is not None
    assert rcp_monitor.radio == "radio1"
    assert "rcp-health-monitor" in services.started
    rcp_monitor._log_source_factory()
    assert (wisun.log_sources_opened, thread.log_sources_opened) == (1, 0)


def test_no_mesh_skips_the_monitor() -> None:
    rcp_monitor, services = _init_meshes([])
    assert rcp_monitor is None
    assert services.skipped == ["rcp-health-monitor"]


def test_only_wsbrd_logs_radio_faults_in_the_monitored_form() -> None:
    assert WSBRD_CAPABILITIES.logs_rcp_faults is True
    assert OPENTHREAD_CAPABILITIES.logs_rcp_faults is False
