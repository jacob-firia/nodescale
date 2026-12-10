# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The whole site in one read: every node's values, active alarms and commissioning checklist."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import Field, SerializerFunctionWrapHandler, field_serializer, model_serializer

from src.core.commissioning.use_cases.schemas.commissioning_schemas import NodeChecklistResponse
from src.core.devices.enums import AlarmType, SyncStatusEnum
from src.core.devices.rules.freshness import Quality
from src.core.devices.schemas.advanced_schemas import bytes_as_base64
from src.core.shared.schemas.camel_model import CamelModel


class SnapshotValue(CamelModel):
    """One property of a node, as the snapshot gives it: its value, what it is, and any write in flight.

    The value and sync fields are the ones ``/advanced/values`` serves for the property, the label
    and unit the ones its schema's hints give. A field with nothing to say is left out.
    """

    value: Optional[Any] = Field(default=None, description="The value the node last reported")
    label: Optional[str] = Field(default=None, description="The property's name in words, from its spec")
    unit: Optional[str] = Field(default=None, description="The value's unit, from its spec")
    desired: Optional[Any] = Field(default=None, description="A value written to the node and not yet confirmed")
    sync_status: Optional[SyncStatusEnum] = Field(default=None, description="Where a written value stands")
    stuck: Optional[bool] = Field(default=None, description="True when a write has gone unconfirmed too long")

    @field_serializer("value", "desired")
    def _bytes_safe(self, value: Any) -> Any:
        # A byte-string property (a register dump, a trace) would otherwise be UTF-8 decoded and fail.
        return bytes_as_base64(value)

    @model_serializer(mode="wrap")
    def _leave_out_empty(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        return {key: value for key, value in handler(self).items() if value is not None}


class SnapshotAlarm(CamelModel):
    """One alarm on a node's list: live, or returned to normal and waiting to be acknowledged."""

    alarm_id: int = Field(description="The alarm's id on its node (0-63)")
    type: AlarmType = Field(description="The alarm's type, which names it")
    message: str = Field(description="The alarm in words")
    severity: Literal["critical", "warning", "info"] = Field(
        description="The gateway's severity tier, the one its telemetry and dashboards use"
    )
    started_at: datetime = Field(description="When the alarm started")
    acknowledged: bool = Field(description="True once an operator has acknowledged it")
    returned_to_normal: bool = Field(
        description="True once its cause has cleared; only then can it be acknowledged, which archives it"
    )


class SnapshotNode(CamelModel):
    """One node: what `/advanced/values`, its active alarms and its checklist say, read together."""

    node_id: str = Field(description="The node")
    name: str = Field(description="The node's name")
    device_id: str = Field(description="The node's radio address")
    online: bool = Field(description="Whether the node is online")
    quality: Quality = Field(description="How fresh the node's values are, as `/advanced/values` states it")
    values: dict[str, dict[str, SnapshotValue]] = Field(
        description="Every property the node reports, by feature set then property"
    )
    alarms: list[SnapshotAlarm] = Field(
        description="The alarms on the node's list, newest first: each live one, and each returned to normal "
        "that no one has acknowledged yet"
    )
    checklist: NodeChecklistResponse = Field(description="What the node still needs before it is in service")


class SiteSnapshotResponse(CamelModel):
    """Every node on the site, read at one time."""

    as_of: datetime = Field(description="The server's time when the snapshot was read")
    nodes: list[SnapshotNode] = Field(description="Every commissioned node, ordered by node id")
