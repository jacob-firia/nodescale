# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Scenario routes for MockNet control plane."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, cast

from fastapi import APIRouter, HTTPException, Request

from src.simulation.mock.control.schemas import (
    ScenarioInfo,
    ScenarioListResponse,
    StartScenarioResponse,
)

if TYPE_CHECKING:
    from src.simulation.mock.network import MockNetwork

log = logging.getLogger(__name__)
router = APIRouter(prefix="/scenarios", tags=["Scenarios"])


def get_network(request: Request) -> MockNetwork:
    """Get MockNetwork from app state."""
    from src.simulation.mock.network import MockNetwork as _MockNetwork

    return cast(_MockNetwork, request.app.state.network)


@router.get("", response_model=ScenarioListResponse)
async def list_scenarios(request: Request) -> ScenarioListResponse:
    """List available scenarios."""
    network = get_network(request)

    scenarios_data = network.list_scenarios()
    scenarios = [ScenarioInfo(**s) for s in scenarios_data]

    return ScenarioListResponse(scenarios=scenarios)


@router.post("/{name}/start", response_model=StartScenarioResponse)
async def start_scenario(request: Request, name: str) -> StartScenarioResponse:
    """Start a scenario by name.

    This will stop any currently running scenario and start the specified one.
    """
    network = get_network(request)

    try:
        await network.start_scenario(name)

        return StartScenarioResponse(
            success=True,
            scenario=name,
            node_count=len(network.registry),
            error=None,
        )
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=f"Scenario '{name}' not found") from e
    except ValueError as e:
        # Unknown mock-node template (or otherwise unloadable scenario content):
        # fail loud as a 422 with the message, never a 500.
        # A scenario naming a template no composed pack provides
        # reaches here via NodeFactory.create_node's "Unknown template" ValueError,
        # which names the composed availables — the code-shaped-absence contract.
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:
        log.exception(f"Failed to start scenario '{name}'")
        return StartScenarioResponse(
            success=False,
            scenario=name,
            node_count=0,
            error=str(e),
        )


@router.post("/{name}/stop", response_model=StartScenarioResponse)
async def stop_scenario(request: Request, name: str) -> StartScenarioResponse:
    """Stop the current scenario.

    Note: The 'name' parameter is validated but the current scenario is stopped
    regardless of what's passed. Use this to ensure idempotent operations.
    """
    network = get_network(request)

    current = network.current_scenario
    if current and current.name != name:
        raise HTTPException(status_code=400, detail=f"Scenario '{name}' is not running. Current: '{current.name}'")

    try:
        await network.stop_scenario()

        return StartScenarioResponse(
            success=True,
            scenario=name,
            node_count=0,
            error=None,
        )
    except Exception as e:
        log.exception(f"Failed to stop scenario '{name}'")
        return StartScenarioResponse(
            success=False,
            scenario=name,
            node_count=0,
            error=str(e),
        )
