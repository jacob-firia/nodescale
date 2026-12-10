# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pydantic schemas for MockNet proxy endpoints.

IMPORTANT: These schemas have corresponding duplicates in:
    src/simulation/mock/control/schemas.py

This duplication exists because:
1. src/simulation/mock/ is semi-independent from the gateway (can run standalone)
2. src/features/dev/ is part of the gateway and uses its own conventions

When modifying these schemas, ensure you update BOTH files to maintain
compatibility between the control plane and gateway proxy.

Fields that MUST stay synchronized:
- MockNetStatusResponse <-> MockNetStatus
- MockNetNodeSummary <-> MockNodeSummary
- MockNetNodeFirmware <-> NodeFirmware
- MockNetNodeCommandRequest <-> NodeCommand
- MockNetCommandResponse <-> CommandResponse
- MockNetScenarioInfo <-> ScenarioInfo
"""

from typing import Any, Literal

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel

# ===========================================================================
# Status Schemas
# ===========================================================================


class MockNetStatusResponse(CamelModel):
    """MockNet status from control plane."""

    running: bool = Field(..., description="Whether the network is running")
    scenario: str | None = Field(None, description="Name of current scenario")
    node_count: int = Field(..., description="Total number of nodes")
    online_count: int = Field(..., description="Number of online nodes")
    offline_count: int = Field(..., description="Number of offline nodes")
    nodes_by_type: dict[str, int] = Field(default_factory=dict, description="Node counts by type")


# ===========================================================================
# Node Schemas
# ===========================================================================


class MockNetNodeFirmware(CamelModel):
    """Node firmware state."""

    main_cur: float = Field(..., description="Current main SoC version")
    main_set: float = Field(..., description="Target main SoC version")
    main_pct: int = Field(..., description="Main SoC update progress")
    coproc_cur: float = Field(..., description="Current coprocessor version")
    coproc_set: float = Field(..., description="Target coprocessor version")
    coproc_pct: int = Field(..., description="Coprocessor update progress")


class MockNetNodeSummary(CamelModel):
    """Summary of a single mock node.

    The readings common to every node kind. A pack whose node kinds report
    more gives a subclass in the ``mocknet_node`` response model slot.
    """

    id: str = Field(..., description="Node identifier")
    type: str = Field(..., description="Node type")
    online: bool = Field(..., description="Online status")
    uptime_seconds: int = Field(..., description="Uptime in seconds")
    lamp_status: Literal["RED", "YELLOW", "GREEN"] = Field(..., description="Indicator lamp status")
    alarms_active: int = Field(..., description="Active alarm bitmask")
    alarms_rtn: int = Field(..., description="RTN alarm bitmask")
    firmware: MockNetNodeFirmware = Field(..., description="Firmware state")
    temperatures: dict[str, float | None] = Field(
        default_factory=dict, description="Temperature readings in °C by channel; null for a broken sensor"
    )


class MockNetNodeListResponse(CamelModel):
    """Paginated node list response."""

    nodes: list[MockNetNodeSummary] = Field(..., description="List of nodes")
    total: int = Field(..., description="Total node count")
    next_cursor: str | None = Field(None, description="Cursor for next page")


class MockNetCommandResponse(CamelModel):
    """Response from a node command."""

    success: bool = Field(..., description="Whether command succeeded")
    device_id: str = Field(..., description="Target device ID")
    command: str = Field(..., description="Command executed")
    result: dict[str, Any] = Field(default_factory=dict, description="Command result")
    error: str | None = Field(None, description="Error message if failed")


class MockNetFleetCommandResponse(CamelModel):
    """Response from a fleet-wide control command."""

    success: bool = Field(..., description="Whether the command succeeded")
    command: str = Field(..., description="Fleet command executed")
    affected: int = Field(..., description="Number of nodes the command changed")
    auto_restore_after_seconds: float | None = Field(
        None, description="Seconds until the scheduled fleet_online, if requested"
    )
    delay_ms: list[float] | None = Field(
        None, description="fleet_link_quality: the [min, max] transit delay now on every link, or null for none"
    )
    loss_rate: float | None = Field(None, description="fleet_link_quality: the share of responses each link now loses")
    error: str | None = Field(None, description="Error message if failed")


class MockNetCommandAndWaitResponse(CamelModel):
    """Response from a node command that drove poll cycles and read settled state."""

    success: bool = Field(..., description="Whether the command succeeded")
    device_id: str = Field(..., description="Target device ID")
    command: str = Field(..., description="Command executed")
    result: dict[str, Any] = Field(default_factory=dict, description="Command result")
    error: str | None = Field(None, description="Error message if failed")
    polled: int = Field(..., description="Mesh poll cycles driven before reading state")
    node: MockNetNodeSummary = Field(..., description="Settled node state after polling")


# ===========================================================================
# Received-Writes Ledger Schemas (in-process MockNetwork only — no control
# plane duplicate; the ledger is served straight off the node objects)
# ===========================================================================


class MockNetReceivedWrite(CamelModel):
    """One desired-property delivery observed by a mock node."""

    feature_set: str = Field(..., description="Feature set name (e.g. 'node')")
    property: str = Field(..., description="Property name (e.g. 'do_id')")
    value: Any = Field(None, description="Delivered value (JSON-safe)")
    ts: float = Field(..., description="Unix timestamp of the delivery")


class MockNetReceivedWritesResponse(CamelModel):
    """A node's received-writes ledger."""

    device_id: str = Field(..., description="Device identifier")
    writes: list[MockNetReceivedWrite] = Field(..., description="Deliveries, oldest first")
    total: int = Field(..., description="Number of entries in the ledger")


class MockNetReceivedWritesClearResponse(CamelModel):
    """Response from clearing a node's received-writes ledger."""

    device_id: str = Field(..., description="Device identifier")
    cleared: int = Field(..., description="Number of entries removed")


# ===========================================================================
# Scenario Schemas
# ===========================================================================


class MockNetScenarioInfo(CamelModel):
    """Information about a scenario."""

    name: str = Field(..., description="Scenario name")
    description: str = Field(..., description="Scenario description")
    node_count: int = Field(..., description="Number of nodes in scenario")
    source: Literal["builtin", "custom"] = Field(..., description="Scenario source")
    active: bool = Field(..., description="Whether this scenario is active")


class MockNetScenarioListResponse(CamelModel):
    """List of available scenarios."""

    scenarios: list[MockNetScenarioInfo] = Field(..., description="Available scenarios")


class MockNetStartScenarioResponse(CamelModel):
    """Response from starting a scenario."""

    success: bool = Field(..., description="Whether scenario started")
    scenario: str = Field(..., description="Scenario name")
    node_count: int = Field(..., description="Number of nodes started")
    error: str | None = Field(None, description="Error message if failed")


# ===========================================================================
# Reset Schema
# ===========================================================================


class MockNetResetResponse(CamelModel):
    """Response from reset operation."""

    success: bool = Field(..., description="Whether reset succeeded")
    message: str = Field(..., description="Status message")


class MockNetTagRegistryResetResponse(CamelModel):
    """Response from clearing the in-memory asset-tag registry."""

    status: Literal["ok"] = Field(..., description="Outcome of the registry clear operation.")


class MockNetGatewayStateResetResponse(CamelModel):
    """Response from clearing gateway-side twin state for mock nodes."""

    sync_states_cleared: int = Field(..., description="Mesh nodes whose property sync states were cleared.")
    configs_cleared: int = Field(..., description="node-* NodeConfig rows rewritten.")


# ===========================================================================
# Toggle Schemas (in-process MockNetwork)
# ===========================================================================


class MockNetToggleResponse(CamelModel):
    """Response after toggling the mock network."""

    running: bool
    scenario: str | None = None
    node_count: int = 0
    online_count: int = 0
    offline_count: int = 0
