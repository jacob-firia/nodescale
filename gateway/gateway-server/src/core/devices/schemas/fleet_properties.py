# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fleet-scale property read.

One request, many nodes, the same values the per-node ``advanced/values``
endpoint serves. It exists so the tools that ask fleet-wide questions —
"which nodes have not taken the new setting?" — ask them once, not once per
node: a hundred sequential requests is not a question anyone asks twice.

Two shape decisions are load-bearing:

**Read status is per node and never folded into a property state.** A node the
gateway has never heard from reports ``unread`` with an empty properties map,
not a map of nulls. A null that means "no answer" is indistinguishable from a
null that means "the device says null", and a caller that cannot tell them
apart will eventually treat silence as a value.

**Nodes the caller named that are not nodes come back in their own list**
rather than being dropped. A response missing a requested node otherwise looks
identical to a node with nothing to report.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import Field

from src.core.devices.rules.freshness import Quality
from src.core.devices.schemas.advanced_schemas import PropertyValueInfo
from src.core.shared.schemas.camel_model import CamelModel

ReadStatus = Literal["ok", "unread"]


class FleetNodeProperties(CamelModel):
    """One node's slice of a fleet property read."""

    read_status: ReadStatus = Field(
        ...,
        description=(
            "'ok' when the gateway holds reported data for this node; 'unread' when the "
            "node exists but has never reported (properties will be empty). Never "
            "folded into a property's sync status — an unread node is not a device state."
        ),
    )
    online: bool = Field(..., description="Whether the device is currently reachable.")
    quality: Quality = Field(
        "bad",
        description=(
            "How fresh this node's reported data is: 'good' when it was heard "
            "within a poll interval, 'stale' when it is online but has gone quiet, 'bad' "
            "when it is offline or has never been heard. It qualifies every property below "
            "— a 'synced' block on a stale node means reported matched desired the last "
            "time the node spoke, which may be minutes ago. Carried once per node rather "
            "than on each block because it is a fact about the node, and a fleet answer "
            "repeats a per-property field two hundred times."
        ),
    )
    commissioned_at: Optional[datetime] = Field(
        None,
        description="When this node was put into service; null if it never was.",
    )
    properties: dict[str, dict[str, PropertyValueInfo]] = Field(
        default_factory=dict,
        description="Judged property blocks keyed by feature_set -> property_name.",
    )


class FleetPropertiesResponse(CamelModel):
    """Response for GET /api/v1/nodes/properties."""

    nodes: dict[str, FleetNodeProperties] = Field(
        default_factory=dict,
        description="Per-node results keyed by node ID.",
    )
    unknown_nodes: list[str] = Field(
        default_factory=list,
        description=(
            "Requested node IDs that are not nodes on this gateway. Reported "
            "explicitly rather than omitted, so a caller can tell a typo from a device "
            "with nothing to say."
        ),
    )
    timestamp: datetime = Field(..., description="When this snapshot was taken.")
