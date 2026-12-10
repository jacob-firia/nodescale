# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI control plane server for MockNet."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.composition.route_clashes import check_routes
from src.simulation.mock.control.routes.nodes import router as mock_nodes_router
from src.simulation.mock.control.routes.scenarios import router as scenarios_router
from src.simulation.mock.control.routes.status import router as status_router
from src.simulation.mock.control.routes.world import router as world_router

if TYPE_CHECKING:
    from collections.abc import Iterable

    from src.simulation.mock.network import MockNetwork

log = logging.getLogger(__name__)

# The composed packs' control routes (``PackRegistration.mock_control_routers``),
# mounted after the core's by every control app built from here on.
_pack_control_routers: tuple[APIRouter, ...] = ()


def set_pack_control_routers(routers: Iterable[APIRouter]) -> None:
    """Make the composed packs' control routers the ones a control app mounts beside the core's.

    Called by ``NodeFactory.compose`` for each product, so it replaces the
    previous product's routers.
    """
    global _pack_control_routers
    _pack_control_routers = tuple(routers)


def create_control_app(network: MockNetwork) -> FastAPI:
    """Create FastAPI application for MockNet control plane.

    Args:
        network: MockNetwork instance to control.

    Returns:
        Configured FastAPI application.

    Warning:
        This server has permissive CORS settings (allow_origins=["*"]) for
        development convenience. NEVER expose this server to production
        networks or the public internet.
    """
    # Security warning - this is a development tool only
    log.warning(
        "⚠️  MockNet Control Plane starting with permissive CORS (allow_origins=['*']). "
        "This server is for DEVELOPMENT ONLY. Do NOT expose to production networks!"
    )

    app = FastAPI(
        title="MockNet Control Plane",
        description=(
            "HTTP API for controlling the MockNet simulated IoT network.\n\n"
            "**⚠️ DEVELOPMENT ONLY** - This server has permissive CORS settings. "
            "Do NOT expose to production networks or the public internet."
        ),
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    # Add CORS middleware - permissive for development
    # WARNING: This allows any origin. Do not use in production.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Store network reference in app state
    app.state.network = network

    # Register routers
    app.include_router(status_router)
    app.include_router(mock_nodes_router)
    app.include_router(scenarios_router)
    app.include_router(world_router)
    for pack_router in _pack_control_routers:
        app.include_router(pack_router)
    # A second route at a method and path already mounted could never answer.
    check_routes(app.routes)

    @app.get("/", tags=["Root"])
    async def root() -> dict[str, object]:
        """Root endpoint with API info."""
        return {
            "name": "MockNet Control Plane",
            "version": "1.0.0",
            "docs": "/docs",
            "endpoints": {
                "status": "GET /status",
                "nodes": "GET /nodes",
                "mock_node_detail": "GET /nodes/{id}",
                "node_command": "POST /nodes/{id}/command",
                "fleet_command": "POST /fleet/command",
                "scenarios": "GET /scenarios",
                "start_scenario": "POST /scenarios/{name}/start",
                "stop_scenario": "POST /scenarios/{name}/stop",
                "reset": "POST /reset",
            },
        }

    return app
