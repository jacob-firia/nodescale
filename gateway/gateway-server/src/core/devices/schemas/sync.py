# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Digital Twin Property Sync schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import Field

from src.core.devices.enums import SyncStatusEnum
from src.core.devices.rules.freshness import Quality
from src.core.shared.schemas.camel_model import CamelModel


class PropertySyncInfo(CamelModel):
    """Sync state information for a single property.

    Used by frontend <twin-control> component to show sync status.
    """

    desired: Any = Field(..., description="Value user requested")
    reported: Optional[Any] = Field(None, description="Last value device reported (None if not yet reported)")
    syncStatus: SyncStatusEnum = Field(..., description="Current sync state")  # noqa: N815
    autoCaptured: bool = Field(  # noqa: N815
        False,
        description="True if value was auto-captured from device, False if user-set",
    )
    isWritable: bool = Field(  # noqa: N815
        False,
        description=(
            "Property accepts writes (has WRITE access bit). " "False for read-only properties or unknown features."
        ),
    )
    isPersistent: bool = Field(  # noqa: N815
        False,
        description=(
            "Property is persisted to firmware NV (RW_NV). "
            "True values may be written to offline devices and will be replayed on reconnect; "
            "False values must be written only while the device is online."
        ),
    )
    isVolatile: bool = Field(  # noqa: N815
        False,
        description=(
            "Property is VOLATILE (PROP_ACCESS_VOLATILE). Firmware excludes it from "
            "fget and routine differential get responses; the gateway must explicitly "
            "force-fetch via ondemand_targets (POST /api/v1/nodes/{id}/force-read)."
        ),
    )
    quality: Quality = Field(
        "bad",
        description=(
            "How fresh the device evidence behind this block is: 'good' when the "
            "device was heard within a poll interval, 'stale' when it is online but has gone "
            "quiet, 'bad' when it is offline or has never been heard. Read it alongside "
            "syncStatus: 'synced' only ever means reported matched desired the last time the "
            "device spoke, so on a stale device it is a memory rather than a reading. Device "
            "fact, not a property one — every property in a response carries the same value."
        ),
    )
    stuck: bool = Field(
        False,
        description=(
            "The gateway's judgment that this write has been unconverged too long to be "
            "ordinary: pending, on an online device, for more than about two poll intervals. "
            "Computed server-side so every consumer agrees; never true for an offline device "
            "(that is waiting on the radio) or a non-persistent property (it never rides a "
            "second poll)."
        ),
    )
    reason: Optional[str] = Field(
        None,
        description=(
            "Why the property is stuck: 'timeout' (the device has not answered with the "
            "value), 'refused' (the device answered and declined the write) or "
            "'refused: code N' (the node's application refused the value with code N; "
            "a code it remembers holds the value back until a different one is asked for). "
            "Null unless stuck. Otherwise a refusal is not terminal: the write keeps riding the poll."
        ),
    )
    pendingSince: Optional[datetime] = Field(  # noqa: N815
        None,
        description=(
            "UTC timestamp when the current pending episode began. One episode has one "
            "value: a retry of the same target does not restart it, so the age an operator "
            "reads is the age of the problem, not of the last attempt."
        ),
    )
    sentAt: Optional[datetime] = Field(None, description="UTC timestamp when value was sent to device")  # noqa: N815
    errorMessage: Optional[str] = Field(None, description="Error description if syncStatus is error")  # noqa: N815
    undoValue: Optional[Any] = Field(  # noqa: N815
        None,
        description=(
            "What the device last reported before the standing target was accepted — "
            "the value an operator's Undo writes back. None when there is nothing to "
            "undo to, or when the device has never reported the property."
        ),
    )


class PropertySyncStatusResponse(CamelModel):
    """Response for GET /nodes/{id}/properties/sync endpoint.

    Returns all non-synced properties for a node, organized by feature set.
    """

    node_id: str = Field(..., description="Node identifier")
    online: bool = Field(..., description="Whether device is currently online")
    properties: dict[str, dict[str, PropertySyncInfo]] = Field(
        default_factory=dict,
        description="Property sync states by feature_set.property_name",
    )
    timestamp: datetime = Field(..., description="When this snapshot was taken")
