# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Control plane route modules."""

from src.simulation.mock.control.routes.nodes import router as mock_nodes_router
from src.simulation.mock.control.routes.scenarios import router as scenarios_router
from src.simulation.mock.control.routes.status import router as status_router

__all__ = ["mock_nodes_router", "scenarios_router", "status_router"]
