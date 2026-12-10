# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Commissioning feature Pydantic schemas."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import Field

from src.core.devices.schemas.base import NodeLocation
from src.core.shared.schemas.camel_model import CamelModel


class DiscoveredNode(CamelModel):
    """Discovered but uncommissioned mesh network node."""

    mac_address: str
    ip_address: str
    port: int
    rssi: Optional[int] = Field(None, description="Signal strength")
    last_seen: datetime
    roles: dict[str, bool] = Field(
        default_factory=dict,
        description=(
            "Every capability role this node reports, keyed by canonical role name "
            "(shared/features_desc.py:ROLES). An OPEN map: the schema names no "
            "role, so a pack-contributed role reaches the wire without a core schema "
            "edit and a product declares no vocabulary it cannot populate. "
            "Several roles may hold at once, which is why this is a map rather than a single label."
        ),
    )
    device_type: Optional[str] = Field(
        default=None,
        description=(
            "DEPRECATED: use the `roles` map, which reports every role the node carries "
            "instead of collapsing them to one. "
            "The node's device kind, the highest-priority kind its firmware-reported "
            "feature sets match; will be removed in a future major version."
        ),
    )
    firmware_version: Optional[str] = None


class DiscoveredNodesResponse(CamelModel):
    """Response containing discovered nodes list."""

    nodes: list[DiscoveredNode]
    scan_timestamp: datetime
    total_found: int


class DiscoveredNodesListResponse(CamelModel):
    """Paginated response for GET /api/v1/commissioning/discovered-nodes."""

    items: list[DiscoveredNode]
    total_count: int
    has_more: bool = False


class CommissioningRequest(CamelModel):
    """Request to commission a new node."""

    mac_address: str
    node_id: str
    name: str
    location: NodeLocation
    override_existing: bool = False


class CommissioningResponse(CamelModel):
    """Response after commissioning a node."""

    status: str
    node_id: str
    message: str
    commissioned_at: datetime


class RecentlyCommissioned(CamelModel):
    """Summary of a recently commissioned node."""

    id: str
    name: str
    commissioned_at: datetime
    commissioned_by: str


class CommissioningSummaryResponse(CamelModel):
    """Summary statistics for commissioning page."""

    pending_count: int = Field(description="Discovered but not commissioned")
    commissioned_count: int = Field(description="Commissioned devices")
    discovered_count: int = Field(description="Total on mesh")
    recently_commissioned: list[RecentlyCommissioned] = Field(description="Last 10 commissioned within 7 days")


class ChecklistItem(CamelModel):
    """One thing a node needs before it is in service."""

    kind: Literal["name", "setting", "in_service"] = Field(
        description="'name': the node has a name other than the one it was given on discovery;"
        " 'setting': a setting its spec marks commission;"
        " 'in_service': the node is put in service (only for a kind that has a service state)"
    )
    label: str = Field(description="What to show a person")
    state: Literal["missing", "pending", "done"] = Field(
        description="'done' once a write of it has synced on the node (for a name, once it is renamed);"
        " 'pending' while a write waits for the node to report it back; 'missing' otherwise."
        " A value the node only reported itself, such as its default, is missing."
    )
    feature_set: Optional[str] = Field(
        None,
        description="The feature set of the property the item stands for: the setting's, or for 'in_service'"
        " the service-state property's, which only PATCH /nodes/{id}/commissioned writes; none for the name",
    )
    property_name: Optional[str] = Field(
        None, description="The name of that property: the setting's, or the service state's; none for the name"
    )
    action: Optional[Literal["put-in-service"]] = Field(
        None,
        description="What an agent may do to complete this item: 'put-in-service' only on the in-service"
        " item of a kind whose service state moves no hardware; none where a person must act",
    )


class NodeChecklistResponse(CamelModel):
    """What a node still needs before it is in service: the one list every client reads."""

    node_id: str = Field(description="The node")
    complete: bool = Field(description="True when every item is done")
    items: list[ChecklistItem] = Field(
        description="The name first, then each commission setting in schema order, then, for a kind that has"
        " a service state, whether the node is in service"
    )
