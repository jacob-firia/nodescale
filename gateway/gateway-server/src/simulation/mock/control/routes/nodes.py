# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node routes for MockNet control plane."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, cast

from fastapi import APIRouter, HTTPException, Request

from src.simulation.mock.control.schemas import (
    CommandResponse,
    MockNodeSummary,
    NodeCommand,
    NodeFirmware,
    NodeListResponse,
)

if TYPE_CHECKING:
    from src.simulation.mock.network import MockNetwork

log = logging.getLogger(__name__)
router = APIRouter(prefix="/nodes", tags=["Nodes"])


def get_network(request: Request) -> MockNetwork:
    """Get MockNetwork from app state."""
    from src.simulation.mock.network import MockNetwork as _MockNetwork

    return cast(_MockNetwork, request.app.state.network)


def node_state_to_summary(state: Any) -> MockNodeSummary:
    """Convert NodeState to MockNodeSummary."""
    return MockNodeSummary(
        id=state.device_id,
        type=state.node_type,
        online=state.online,
        uptime_seconds=state.uptime_seconds,
        lamp_status=state.lamp_status,
        alarms_active=state.alarms_active,
        alarms_rtn=state.alarms_rtn,
        firmware=NodeFirmware(
            main_cur=state.firmware_main_cur,
            main_set=state.firmware_main_set,
            main_pct=state.firmware_main_pct,
            coproc_cur=state.firmware_coproc_cur,
            coproc_set=state.firmware_coproc_set,
            coproc_pct=state.firmware_coproc_pct,
        ),
        temperatures=state.temperatures,
        **state.extra,
    )


@router.get("", response_model=NodeListResponse)
async def list_nodes(
    request: Request,
    limit: int = 50,
    cursor: str | None = None,
) -> NodeListResponse:
    """List nodes with pagination.

    Args:
        limit: Maximum number of nodes to return (default 50)
        cursor: Cursor for pagination (device ID to start after)
    """
    network = get_network(request)

    states, next_cursor = network.registry.get_states(limit=limit, cursor=cursor)
    summaries = [node_state_to_summary(s) for s in states]

    return NodeListResponse(
        nodes=summaries,
        total=len(network.registry),
        next_cursor=next_cursor,
    )


@router.get("/{device_id}", response_model=MockNodeSummary)
async def get_node(request: Request, device_id: str) -> MockNodeSummary:
    """Get a specific node by ID."""
    network = get_network(request)

    node = network.get_node(device_id)
    if not node:
        raise HTTPException(status_code=404, detail=f"Node '{device_id}' not found")

    state = node.get_state()
    return node_state_to_summary(state)


@router.post("/{device_id}/command", response_model=CommandResponse)
async def send_command(
    request: Request,
    device_id: str,
    command: NodeCommand,
) -> CommandResponse:
    """Send a command to a node.

    Available commands:
    - set_online: Set node online/offline status
      Args: {"online": true/false}
    - set_property: Override one reported property
      Args: {"feature": "node", "prop": "uptime", "value": 5}
    - reset: Reset node to initial state
      Args: {}

    and every other verb ``MockNetwork.send_command`` dispatches: the core's
    and the composed packs' (``mock_verbs``).
    """
    network = get_network(request)

    try:
        result = await network.send_command(device_id, command.command, command.args)
        return CommandResponse(
            success=True,
            device_id=device_id,
            command=command.command,
            result=result,
            error=None,
        )
    except ValueError as e:
        # Client error - invalid command or missing node
        error_msg = str(e)
        if "not found" in error_msg.lower():
            raise HTTPException(status_code=404, detail=error_msg) from e
        raise HTTPException(status_code=400, detail=error_msg) from e
    except Exception as e:
        # Server error - unexpected failure
        log.exception("Command failed")
        raise HTTPException(status_code=500, detail=f"Internal error: {e}") from e


@router.get("/{device_id}/tag-scanner")
async def get_tag_scanner_state(request: Request, device_id: str) -> dict[str, Any]:
    """In-process probe of a node's TagScanner state.

    Returns settings, observed-tag table, alarm bitmasks, and the
    simulated clock without waiting for a CoAP poll cycle.
    """
    network = get_network(request)
    node = network.registry.get(device_id)
    if node is None:
        raise HTTPException(status_code=404, detail=f"node '{device_id}' not found")
    scanner = getattr(node, "_tag_scanner", None)
    if scanner is None:
        raise HTTPException(status_code=409, detail=f"node '{device_id}' has no tag scanner")
    return {
        "settings": {
            "scan_en": scanner.scan_en,
            "scan_interval": scanner.scan_interval,
            "rssi_thresh": scanner.rssi_thresh,
            "tag_timeout": scanner.tag_timeout,
        },
        "table": [
            {
                "mac": t.mac,
                "rssi": t.rssi,
                "lastSeenSeconds": t.last_seen_seconds,
            }
            for t in scanner.tags
        ],
        "alarms": {
            "active": scanner.alarms_active,
            "rtn": scanner.alarms_rtn,
            "ack": scanner.alarms_ack,
        },
        "simulatedClockSeconds": scanner._now_seconds,
    }
