# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Observability feature dependencies."""

from __future__ import annotations

from fastapi import Request  # noqa: TC002

from src.api.dependencies._resolver import _resolve_from_state
from src.core.observability.use_cases.mesh_trend_service import MeshTrendService
from src.core.observability.use_cases.observability_service import ObservabilityService

# The ``app.state`` name the composition root publishes the mesh's
# performance monitor under (its former name).
_PERFORMANCE_MONITOR_STATE = "performance_monitor"


async def get_observability_service(request: Request) -> ObservabilityService:
    """Get ObservabilityService wired to live in-memory buffers."""
    from src.mesh import CoAPTrafficLogger, PerformanceMonitor

    return ObservabilityService(
        traffic_logger=_resolve_from_state(request, "traffic_logger", CoAPTrafficLogger),
        performance_monitor=_resolve_from_state(request, _PERFORMANCE_MONITOR_STATE, PerformanceMonitor),
    )


async def get_mesh_trend_service(request: Request) -> MeshTrendService:
    """Get MeshTrendService wired to both history layers.

    Everything is optional and resolved with ``getattr``: a gateway still
    starting, or one whose mesh never came up, should render an empty chart
    carrying its honest resolution note rather than a 500 that tells the reader
    nothing about which layer is missing.
    """
    state = request.app.state
    return MeshTrendService(
        mesh_service=getattr(state, "mesh_service", None),
        performance_monitor=getattr(state, _PERFORMANCE_MONITOR_STATE, None),
        rollup_repo=getattr(state, "mesh_rollup_repo", None),
        node_registry=getattr(state, "node_registry", None),
    )
