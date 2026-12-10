# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Request models for nodes API endpoints.

These Pydantic models are used exclusively as router body parameters
for input validation.
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import Field

from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.core.shared.schemas.camel_model import CamelModel
from src.mesh.features_desc import NODE_SET


class NodeAcknowledgeRequest(CamelModel):
    """Request to acknowledge specific alarms."""

    alarm_ids: list[str]
    user_id: str


class NodeAcknowledgeAllRequest(CamelModel):
    """Request to acknowledge all alarms for node."""

    user_id: str


class NodeRenameRequest(CamelModel):
    """Request to rename node."""

    name: str = Field(..., min_length=1, max_length=100, description="New name for the node")


class NodePropertiesUpdateRequest(CamelModel):
    """Request to update node properties."""

    properties: dict[str, dict[str, Any]] = Field(
        ...,
        description="Properties to set on the node. Format: {feature_set: {property: value}}",
        json_schema_extra={"example": {NODE_SET: {"do_id": True}}},
    )
    source_kind: SourceKind = Field(..., description="Source kind (e.g. 'operator')")
    source_subsystem: SourceSubsystem = Field(..., description="Source subsystem (e.g. 'operator.device_control')")


class IdentifyRequest(CamelModel):
    """Request to toggle identification mode on a node device."""

    active: bool = Field(True, description="True to activate ID mode, False to deactivate")


class RebootRequest(CamelModel):
    """Request to reboot a node remotely.

    Writes node.rebootTmo on the device; firmware schedules a hard-reset
    (battery FET off, with a soft-reset fallback) after delay_seconds.
    """

    delay_seconds: int = Field(
        default=5,
        ge=1,
        le=300,
        description="Seconds before reboot (1-300, default 5).",
    )


class NodeDetachedRequest(CamelModel):
    """Request to toggle detached config mode."""

    is_detached: bool


class NodeCommissionedRequest(CamelModel):
    """Request to put a node into service, or take it out of it."""

    is_commissioned: bool
    reason: Optional[str] = Field(
        None,
        max_length=280,
        description=(
            "Why the change was made. Recorded on the audit row — worth "
            "sending when a node is leaving service, where 'why' is the "
            "interesting part."
        ),
    )


class CommissionNodeRequest(CamelModel):
    """Request to complete commissioning of a node."""

    # A pack whose commissioning wizard sends more with its last step (the
    # readings it took) gives a subclass of this model, of the same name, in
    # the ``commission_node`` request model slot. The route hands the
    # subclass's own fields to the pack's writer as the readings.

    user_id: Optional[str] = Field(default="web-user", description="User ID performing the commissioning")
    device_name: Optional[str] = Field(
        None,
        min_length=1,
        max_length=100,
        description="Optional device name to set during commissioning (same bounds as NodeRenameRequest)",
    )
