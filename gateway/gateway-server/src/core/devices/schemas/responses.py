# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Response models for nodes API endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel

from .base import AlarmCounts


class TemperatureTrendsResponseFlat(CamelModel):
    """Response for GET /api/nodes/{id}/temperature-trends endpoint.

    Returns temperature trends data for a specific node.
    Supports hours parameter to control time range (default: 12 hours).
    """

    trends: dict[int, list[float]] = Field(description="Temperature trends by sensor ID")
    period_hours: int = Field(description="Time period in hours for the returned trends")


class NodeAcknowledgeResponse(CamelModel):
    """Response for alarm acknowledgment operation."""

    status: str
    acknowledged_count: int
    failed_ids: list[str] = Field(default_factory=list)


class NodeAcknowledgeAllResponse(CamelModel):
    """Response for acknowledge-all operation."""

    acknowledged_count: int
    node_id: str
    new_status: str
    alarm_counts: AlarmCounts


class NodeClearRTNResponse(CamelModel):
    """Response for clear-RTN operation."""

    cleared_count: int
    node_id: str
    new_status: str
    alarm_counts: AlarmCounts


class NodeIdentifyResponse(CamelModel):
    """Response for node identification toggle."""

    status: str
    message: str
    node_id: str
    active: bool


class NodeRebootResponse(CamelModel):
    """Response for node reboot request."""

    status: str
    message: str
    node_id: str
    delay_seconds: int


class NodeResetMeshStatsResponse(CamelModel):
    """Response for mesh statistics reset operation."""

    status: str
    node_id: str
    message: str


class NodeRenameResponse(CamelModel):
    """Response for node rename operation."""

    status: str
    node_id: str
    old_name: str
    new_name: str
    message: str


class NodePropertiesUpdateResponse(CamelModel):
    """Response for properties update operation."""

    status: str = Field(
        ...,
        description=(
            "Status of the operation: queued (all properties accepted), partial "
            "(some accepted, some refused -- see appliedProperties and "
            "failedProperties), failed (none accepted), invalid (nothing validated)"
        ),
    )
    message: str = Field(..., description="Human-readable status message")
    applied_properties: Optional[dict[str, dict[str, Any]]] = Field(
        None, description="Properties that were successfully queued"
    )
    failed_properties: Optional[dict[str, list[str]]] = Field(
        None,
        description=(
            "Properties that were not accepted, keyed by feature set, one "
            "'property: reason' entry each. Covers both validation failures and "
            "device-state refusals (a volatile property cannot be held for a "
            "device that is offline)."
        ),
    )
    timestamp: datetime = Field(..., description="When the request was processed")
    sync_states: Optional[dict[str, dict[str, dict[str, Any]]]] = Field(
        None,
        description="Initial sync states for queued properties. "
        "Format: {feature_set: {property: {syncStatus, desired, queuedAt, ...}}}",
    )


class NodeDetachedResponse(CamelModel):
    """Response for detached config mode toggle."""

    status: str
    node_id: str
    is_detached: bool
    message: str


class NodeCommissionedResponse(CamelModel):
    """Response for the in-service toggle.

    ``device_write_status`` is deliberately surfaced: the gateway record is the
    administrative truth, but ``node.commissioned`` also has to reach the
    device before its firmware will act on it. Reporting the write's verdict
    lets the UI say "in service, still syncing" for a device that is dark right
    now, instead of claiming a state the device has not heard.
    """

    status: str
    node_id: str
    is_commissioned: bool
    commissioned_by: Optional[str] = Field(None, description="Who made the change (None once out of service)")
    device_write_status: str = Field(description="Device property write verdict: queued or failed")
    message: str


class DecommissioningResponse(CamelModel):
    """Response for node decommissioning operation."""

    status: str
    message: str


class BulkDeleteOfflineResponse(CamelModel):
    """Response for bulk delete offline nodes operation."""

    deleted_count: int = Field(description="Number of nodes successfully deleted")
    message: str = Field(description="Human-readable result message")


class CommissionNodeResponse(CamelModel):
    """Response for node commissioning operation."""

    node_id: str = Field(..., description="Node identifier")
    commissioned_at: datetime = Field(..., description="When commissioning was completed")
    commissioned_by: Optional[str] = Field(None, description="User who commissioned the node")
