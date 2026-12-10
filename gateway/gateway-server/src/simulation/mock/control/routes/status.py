# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Status routes for MockNet control plane."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, cast

from fastapi import APIRouter, HTTPException, Request

from src.simulation.mock.control.schemas import (
    FleetCommand,
    FleetCommandResponse,
    MockNetStatus,
    ResetResponse,
)

if TYPE_CHECKING:
    from src.simulation.mock.network import MockNetwork

log = logging.getLogger(__name__)
router = APIRouter(tags=["Status"])


def get_network(request: Request) -> MockNetwork:
    """Get MockNetwork from app state."""
    from src.simulation.mock.network import MockNetwork as _MockNetwork

    return cast(_MockNetwork, request.app.state.network)


@router.get("/status", response_model=MockNetStatus)
async def get_status(request: Request) -> MockNetStatus:
    """Get current MockNet status."""
    network = get_network(request)
    status = network.get_status()
    return MockNetStatus(**status)


@router.post("/reset", response_model=ResetResponse)
async def reset_network(request: Request) -> ResetResponse:
    """Reset MockNet to initial state."""
    network = get_network(request)

    try:
        # Stop current scenario
        await network.stop_scenario()

        # Restart default scenario
        await network.start_scenario(network.default_scenario)

        return ResetResponse(success=True, message=f"Reset to scenario '{network.default_scenario}'")
    except Exception as e:
        log.exception("Reset failed")
        return ResetResponse(success=False, message=str(e))


@router.post("/fleet/command", response_model=FleetCommandResponse)
async def fleet_command(request: Request, command: FleetCommand) -> FleetCommandResponse:
    """Run a fleet-wide control verb against every registered node.

    - ``fleet_offline``: set every node offline. Optional
      ``args.auto_restore_after_seconds`` schedules a deferred ``fleet_online``.
    - ``fleet_online``: bring every node back online (cancels any pending restore).

    Empty fleets are a no-op (``affected: 0``).
    """
    network = get_network(request)
    try:
        result = await network.send_fleet_command(command.command, command.args)
        return FleetCommandResponse(
            success=result.get("success", True),
            command=result.get("command", command.command),
            affected=result.get("affected", 0),
            auto_restore_after_seconds=result.get("auto_restore_after_seconds"),
            error=result.get("error"),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
