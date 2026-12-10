# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What the connector sends: one JSON batch per POST, described by an experimental schema.

A batch names the gateway once and carries events in order::

    {"schema": "nodescale.connector/1", "stability": "experimental",
     "gateway": {"id": ..., "name": ..., "product": ..., "version": ...},
     "sent_at": "2026-11-12T10:00:00+00:00",
     "events": [{"seq": 7, "session": "<hex>", "at": ..., "kind": "heartbeat", "data": {...}}]}

``seq`` rises by one per event, across restarts; ``session`` changes at every start, so a
receiver that keeps the last ``seq`` it stored can drop a repeat (an event resent because the
gateway restarted before it saw the receiver's reply) and notice a gap. Kinds:

- ``heartbeat``: uptime, node counts, alarm counts, health roll-up and the queue's own depth,
  every ``heartbeat_interval_s``. A reading the gateway could not take is ``null``, never 0.
- ``alarm``: one alarm transition (``raise``, ``clear``, ``ack``) with the alarm's state and times.
- ``alarm_state``: every alarm that has not returned to normal, at start, when the connector is
  turned on, and when the receiver asks for it (``resync_id`` is then its request's id).

The models below are the schema. ``connector-payload.schema.json`` beside this file is generated
from them (a test fails when it is stale) and carries ``"x-stability": "experimental"``: fields
may still change, and ``schema`` will change with any change that breaks a reader.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_ID = "nodescale.connector/1"
STABILITY = "experimental"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GatewayIdentity(_Model):
    id: str = Field(description="The gateway's stable identifier (its machine id unless overridden)")
    name: str | None = Field(description="The site name the owner gave the gateway, if any")
    product: str | None = Field(description="The product this gateway runs")
    version: str = Field(description="The gateway server's version")


class NodeCounts(_Model):
    total: int
    online: int


class HealthSummary(_Model):
    state: str = Field(description="Worst-wins roll-up: OK, DEGRADED, DOWN or UNKNOWN")
    non_ok: list[dict[str, Any]] = Field(description="The components that are not OK: component, state, reason")


class QueueSummary(_Model):
    depth: int = Field(description="Events waiting, this heartbeat included")
    dropped: int = Field(description="Events dropped since the gateway started because the queue was full")


class HeartbeatData(_Model):
    uptime_s: int
    nodes: NodeCounts | None
    alarms: dict[str, Any] | None = Field(description="The gateway's alarm counts, as its diagnostics report them")
    health: HealthSummary | None
    queue: QueueSummary


class AlarmRecord(_Model):
    uuid: str
    node_id: str
    device_name: str | None
    feature_set: str
    alarm_id: int
    alarm_type: str | None
    label: str | None
    severity: str | None
    occurrence_count: int
    started_at: str | None
    tripped_at: str | None
    returned_to_normal: bool
    rtn_at: str | None
    acknowledged: bool
    acknowledged_at: str | None


class AlarmData(_Model):
    transition: Literal["raise", "clear", "ack"]
    alarm: AlarmRecord


class AlarmStateData(_Model):
    resync_id: str | None = Field(description="The receiver's request id, or null at start and on turning on")
    alarms: list[AlarmRecord]


class _Event(_Model):
    seq: int = Field(ge=1)
    session: str
    at: str


class HeartbeatEvent(_Event):
    kind: Literal["heartbeat"]
    data: HeartbeatData


class AlarmChangeEvent(_Event):
    kind: Literal["alarm"]
    data: AlarmData


class AlarmStateEvent(_Event):
    kind: Literal["alarm_state"]
    data: AlarmStateData


Event = Annotated[HeartbeatEvent | AlarmChangeEvent | AlarmStateEvent, Field(discriminator="kind")]


class ConnectorBatch(_Model):
    """One POST body from the gateway's outbound connector."""

    model_config = ConfigDict(
        extra="forbid",
        title="NodeScale gateway connector batch",
        json_schema_extra={"x-stability": STABILITY},
    )

    schema_: Literal["nodescale.connector/1"] = Field(alias="schema")
    stability: Literal["experimental"]
    gateway: GatewayIdentity
    sent_at: str
    events: list[Event] = Field(min_length=1)


class ResyncRequest(_Model):
    """What a receiver may answer with to have the open alarms sent again."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(min_length=1, max_length=64)


def make_event(kind: str, data: dict[str, Any], *, seq: int, session: str, at: str) -> dict[str, Any]:
    return {"seq": seq, "session": session, "at": at, "kind": kind, "data": data}


def make_batch(events: list[dict[str, Any]], *, gateway: dict[str, Any], sent_at: str) -> dict[str, Any]:
    return {"schema": SCHEMA_ID, "stability": STABILITY, "gateway": gateway, "sent_at": sent_at, "events": events}


def json_schema() -> dict[str, Any]:
    """The batch's JSON Schema, as committed in connector-payload.schema.json."""
    schema = ConnectorBatch.model_json_schema(by_alias=True)
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": SCHEMA_ID, **schema}
