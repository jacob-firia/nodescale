# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""API schemas for MockNet control plane.

⚠️ IMPORTANT: These schemas have corresponding duplicates in:
    src/api/schemas/dev/mocknet_schemas.py

This duplication exists because:
1. src/simulation/mock/ is semi-independent from the gateway (can run standalone)
2. src/features/dev/ is part of the gateway and uses its own conventions

When modifying these schemas, ensure you update BOTH files to maintain
compatibility between the control plane and gateway proxy.

Fields that MUST stay synchronized:
- MockNetStatus ↔ MockNetStatusResponse
- MockNodeSummary ↔ MockNetNodeSummary
- NodeFirmware ↔ MockNetNodeFirmware
- NodeCommand ↔ MockNetNodeCommandRequest
- CommandResponse ↔ MockNetCommandResponse
- ScenarioInfo ↔ MockNetScenarioInfo
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# ===========================================================================
# Status Schemas
# ===========================================================================


class MockNetStatus(BaseModel):
    """MockNet status response."""

    running: bool = Field(..., description="Whether the network is running")
    scenario: str | None = Field(None, description="Name of current scenario")
    node_count: int = Field(..., description="Total number of nodes")
    online_count: int = Field(..., description="Number of online nodes")
    offline_count: int = Field(..., description="Number of offline nodes")
    nodes_by_type: dict[str, int] = Field(default_factory=dict, description="Node counts by type")


# ===========================================================================
# Node Schemas
# ===========================================================================


class NodeFirmware(BaseModel):
    """Node firmware state."""

    main_cur: float = Field(..., description="Current main SoC version")
    main_set: float = Field(..., description="Target main SoC version")
    main_pct: int = Field(..., description="Main SoC update progress")
    coproc_cur: float = Field(..., description="Current coprocessor version")
    coproc_set: float = Field(..., description="Target coprocessor version")
    coproc_pct: int = Field(..., description="Coprocessor update progress")


class MockNodeSummary(BaseModel):
    """Summary of a single node.

    A node kind's own readings (``NodeState.extra``) follow the common fields,
    by the names the kind gives them.
    """

    model_config = ConfigDict(extra="allow")

    id: str = Field(..., description="Node identifier")
    type: str = Field(..., description="Node type")
    online: bool = Field(..., description="Online status")
    uptime_seconds: int = Field(..., description="Uptime in seconds")
    lamp_status: Literal["RED", "YELLOW", "GREEN"] = Field(..., description="Indicator lamp status")
    alarms_active: int = Field(..., description="Active alarm bitmask")
    alarms_rtn: int = Field(..., description="RTN alarm bitmask")
    firmware: NodeFirmware = Field(..., description="Firmware state")
    temperatures: dict[str, float] = Field(default_factory=dict, description="Temperature readings")


class NodeListResponse(BaseModel):
    """Paginated node list response."""

    nodes: list[MockNodeSummary] = Field(..., description="List of nodes")
    total: int = Field(..., description="Total node count")
    next_cursor: str | None = Field(None, description="Cursor for next page")


class NodeCommand(BaseModel):
    """Command to send to a node.

    ``command`` is validated by the dispatch registry in
    ``MockNetwork.send_command`` (the core's verbs and the composed packs') —
    the single source of truth for the verb set. A Literal here silently
    drifted from that registry (it predated the tag-scanner, ``drop_writes`` /
    ``restore_writes`` and ``set_env_reading`` verbs), so the schema accepts
    any string and an unknown verb surfaces as the dispatcher's 400 with the
    valid-verb list.
    """

    command: str = Field(..., description="Command name (validated by the MockNetwork command registry)")
    args: dict[str, Any] = Field(default_factory=dict, description="Command arguments")


class CommandResponse(BaseModel):
    """Response from a node command."""

    success: bool = Field(..., description="Whether command succeeded")
    device_id: str = Field(..., description="Target device ID")
    command: str = Field(..., description="Command executed")
    result: dict[str, Any] = Field(default_factory=dict, description="Command result")
    error: str | None = Field(None, description="Error message if failed")


# ===========================================================================
# Fleet Command Schemas
# ===========================================================================


class FleetCommand(BaseModel):
    """Fleet-wide control command targeting every node in the registry."""

    command: Literal[
        "fleet_offline",
        "fleet_online",
    ] = Field(..., description="Fleet command name")
    args: dict[str, Any] = Field(default_factory=dict, description="Command arguments")


class FleetCommandResponse(BaseModel):
    """Response from a fleet-wide control command."""

    success: bool = Field(..., description="Whether the command succeeded")
    command: str = Field(..., description="Fleet command executed")
    affected: int = Field(..., description="Number of nodes whose online state was set")
    auto_restore_after_seconds: float | None = Field(
        None, description="Seconds until the scheduled fleet_online, if requested"
    )
    error: str | None = Field(None, description="Error message if failed")


# ===========================================================================
# Scenario Schemas
# ===========================================================================


class ScenarioInfo(BaseModel):
    """Information about a scenario."""

    name: str = Field(..., description="Scenario name")
    description: str = Field(..., description="Scenario description")
    node_count: int = Field(..., description="Number of nodes in scenario")
    source: Literal["builtin", "custom"] = Field(..., description="Scenario source")
    active: bool = Field(..., description="Whether this scenario is active")


class ScenarioListResponse(BaseModel):
    """List of available scenarios."""

    scenarios: list[ScenarioInfo] = Field(..., description="Available scenarios")


class StartScenarioResponse(BaseModel):
    """Response from starting a scenario."""

    success: bool = Field(..., description="Whether scenario started")
    scenario: str = Field(..., description="Scenario name")
    node_count: int = Field(..., description="Number of nodes started")
    error: str | None = Field(None, description="Error message if failed")


# ===========================================================================
# Event Log Schemas
# ===========================================================================


class LogEntry(BaseModel):
    """Single log entry."""

    timestamp: str = Field(..., description="ISO timestamp")
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(..., description="Log level")
    source: str = Field(..., description="Log source (device ID or 'system')")
    message: str = Field(..., description="Log message")


class LogListResponse(BaseModel):
    """Paginated log list response."""

    logs: list[LogEntry] = Field(..., description="Log entries")
    total: int = Field(..., description="Total log count")


# ===========================================================================
# Reset Schema
# ===========================================================================


class ResetResponse(BaseModel):
    """Response from reset operation."""

    success: bool = Field(..., description="Whether reset succeeded")
    message: str = Field(..., description="Status message")
