# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pydantic schemas for Advanced Property Editor API."""

import base64
from datetime import datetime
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import Field, field_serializer

from src.core.devices.enums import SyncStatusEnum
from src.core.devices.rules.freshness import Quality
from src.core.shared.schemas.camel_model import CamelModel


def bytes_as_base64(value: Any) -> Any:
    """base64-encode any bytes inside a raw property value, recursively.

    The mesh codec decodes BYTE_STRING properties (``pwr.chgRegs``, a
    pack's traces) to raw Python ``bytes``, which Pydantic serializes by
    UTF-8-decoding — an HTTP 500 on the first byte ≥ 0x80. Encoding here, on
    the model itself, makes every route that serves a property value
    bytes-safe; one node's register snapshot must never take down a
    fleet-scale read.
    """
    if isinstance(value, bytes | bytearray):
        return base64.b64encode(value).decode("ascii")
    if isinstance(value, dict):
        return {k: bytes_as_base64(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [bytes_as_base64(v) for v in value]
    return value


__all__ = [
    "AdvancedSchemaResponse",
    "AdvancedValuesResponse",
    "AlarmHints",
    "BitHint",
    "FeatureSetHints",
    "FeatureSetOrigin",
    "FeatureSetSchema",
    "PropAccessEnum",
    "PropTypeEnum",
    "PropertyHints",
    "PropertySchema",
    "PropertyValueInfo",
    "RefreshAdvancedValuesRequest",
    "SetPropertyRequest",
    "SetPropertyResponse",
    "SyncStatusEnum",
]


class PropAccessEnum(str, Enum):
    """Property access mode."""

    read = "read"
    write = "write"
    read_write = "read_write"
    read_write_nv = "read_write_nv"
    read_nv = "read_nv"
    write_nv = "write_nv"
    # VOLATILE: prop is read-only and excluded from fget / routine differential
    # get. Firmware emits it only when the gateway explicitly force-targets it
    # via ondemand_targets (see PROP_ACCESS_VOLATILE in shared/feature_encoder.py).
    read_vol = "read_vol"
    unknown = "unknown"


class PropTypeEnum(str, Enum):
    """Property data type."""

    bool = "bool"
    uint8 = "uint8"
    uint16 = "uint16"
    uint32 = "uint32"
    int32 = "int32"
    uint64 = "uint64"
    int64 = "int64"
    float = "float"
    float_array = "float_array"
    uint8_array = "uint8_array"
    uint64_array = "uint64_array"
    byte_string = "byte_string"
    text = "text"
    unknown = "unknown"


# ============================================================================
# Schema Endpoint Models
# ============================================================================


class BitHint(CamelModel):
    """One bit of an alarm or bit-field property, as the application names it."""

    label: str = Field(..., description="What the bit means when set")
    severity: Literal["info", "warning", "critical"] = Field(..., description="How serious it is")


class PropertyHints(CamelModel):
    """How to show a property, from the application bundle's spec.cbor (all optional).

    Text is the application author's: show it as text, never as markup.
    """

    label: Optional[str] = Field(None, description="The property's name for a person")
    unit: Optional[str] = Field(None, description="Unit to show after the value, e.g. '°C'")
    decimals: Optional[int] = Field(None, description="Digits after the decimal point")
    min: Optional[float] = Field(None, description="Smallest value an operator may enter")
    max: Optional[float] = Field(None, description="Largest value an operator may enter")
    enum: Optional[dict[str, str]] = Field(None, description="A label per value, keyed by the value in decimal")
    kind: Optional[
        Literal[
            "measurement",
            "setting",
            "state",
            "alarm_state",
            "alarm_bits",
            "alarm_ack",
            "counter",
            "diagnostic",
            "command",
            "mac48",
        ]
    ] = Field(None, description="What sort of property it is")
    writable: Optional[bool] = Field(
        None, description="False when the application keeps a writable property from operators"
    )
    help: Optional[str] = Field(None, description="A sentence about the property")
    commission: Optional[bool] = Field(
        None,
        description="True for a setting that must be written to the node, and synced, before it is put in service;"
        " the node's commissioning checklist lists it until then",
    )
    bits: Optional[dict[str, BitHint]] = Field(None, description="Names of its bits, keyed by bit number")


class AlarmHints(CamelModel):
    """Which of a set's properties make up its alarm pattern, and what each bit means."""

    state: Optional[int] = Field(None, description="Key of the alarm state property")
    active: Optional[int] = Field(None, description="Key of the active-alarm bits")
    rtn: Optional[int] = Field(None, description="Key of the returned-to-normal bits")
    ack: Optional[int] = Field(None, description="Key of the acknowledge property")
    bits: Optional[dict[str, BitHint]] = Field(None, description="Each alarm bit, keyed by bit number")


class FeatureSetHints(CamelModel):
    """How to show a feature set, from the application bundle's spec.cbor."""

    label: Optional[str] = Field(None, description="The set's name for a person")
    help: Optional[str] = Field(None, description="A sentence about the set")
    alarms: Optional[AlarmHints] = Field(None, description="Its alarm pattern")


class FeatureSetOrigin(CamelModel):
    """Where the gateway's knowledge of a feature set comes from."""

    kind: Literal["compiled", "learned"] = Field(
        ...,
        description=(
            "'compiled': the gateway's own data model. 'learned': read from the application "
            "bundle the node runs, uploaded to this gateway"
        ),
    )
    app: Optional[str] = Field(None, description="The application that declares a learned set")
    version: Optional[str] = Field(None, description="Its version")
    bundle_sha: Optional[str] = Field(None, description="SHA-256 of the bundle, hex")
    schema_sha: Optional[str] = Field(None, description="SHA-256 of the set's schema blob, hex")


class PropertySchema(CamelModel):
    """Schema for a single property definition."""

    name: str = Field(..., description="Property name (e.g., 'ledA1', 'uptime')")
    key: int = Field(..., description="Integer key for CBOR encoding")
    prop_type: PropTypeEnum = Field(..., description="Property data type")
    access: PropAccessEnum = Field(..., description="Access mode (read, write, read_write, etc.)")
    description: str = Field("", description="Human-readable description")
    is_writable: bool = Field(..., description="Whether the property can be written")
    init_value: Optional[Any] = Field(None, description="Default initialization value")
    hints: Optional[PropertyHints] = Field(None, description="Display hints, when the application ships them")


class FeatureSetSchema(CamelModel):
    """Schema for a feature set definition."""

    name: str = Field(..., description="Feature set name (e.g., 'node', 'pwr')")
    key: int = Field(..., description="Integer key for CBOR encoding")
    description: str = Field("", description="Human-readable description")
    properties: list[PropertySchema] = Field(default_factory=list, description="List of property schemas")
    origin: FeatureSetOrigin = Field(
        default_factory=lambda: FeatureSetOrigin(kind="compiled"),
        description="Where the gateway's knowledge of the set comes from",
    )
    hints: Optional[FeatureSetHints] = Field(None, description="Display hints, when the application ships them")


class AdvancedSchemaResponse(CamelModel):
    """Response model for GET /advanced/schema endpoint."""

    node_id: str = Field(..., description="Node identifier")
    feature_sets: dict[str, FeatureSetSchema] = Field(
        default_factory=dict, description="Feature set schemas keyed by name"
    )
    timestamp: datetime = Field(..., description="Response timestamp")


# ============================================================================
# Values Endpoint Models
# ============================================================================


class PropertyValueInfo(CamelModel):
    """Information about a property's current value and sync state."""

    @field_serializer("reported", "desired", "undo_value")
    def _serialize_raw_value(self, value: Any) -> Any:
        return bytes_as_base64(value)

    reported: Optional[Any] = Field(None, description="Value reported by device")
    reported_at: Optional[datetime] = Field(
        None,
        description=(
            "UTC timestamp at which the device last reported a different value for this "
            "property. A plain poll carries only what moved past deadband; a full read "
            "(including a Refresh with no body) or a targeted get that repeats an unchanged "
            "value does not re-stamp it. A reading frozen at its source therefore ages here "
            "while the node's own quality stays 'good' — bounded by the gateway's uptime, "
            "since the twin is in memory and the first read after a restart is the first "
            "the gateway has heard of any value. Null when the device has never reported "
            "the property (a gateway-side default has no age)."
        ),
    )
    desired: Optional[Any] = Field(None, description="Value user wants to set (if pending)")
    sync_status: Optional[SyncStatusEnum] = Field(None, description="Sync status if desired value is set")
    stuck: bool = Field(
        False,
        description=(
            "The gateway's judgment that this write has been unconverged too long to be "
            "ordinary: pending, on an online device, for more than about two poll intervals. "
            "Identical to the field of the same name on PropertySyncInfo — both surfaces read "
            "one server-side verdict."
        ),
    )
    reason: Optional[str] = Field(
        None,
        description=(
            "Why the property is stuck: 'timeout' (no answer carrying the value), "
            "'refused' (the device answered and declined) or 'refused: code N' (the "
            "node's application refused the value with code N). Null unless stuck."
        ),
    )
    pending_since: Optional[datetime] = Field(
        None,
        description=(
            "UTC timestamp when the current pending episode began. A retry of the same target does not restart it."
        ),
    )
    sent_at: Optional[datetime] = Field(None, description="UTC timestamp when command was sent")
    error_message: Optional[str] = Field(None, description="Error message if sync failed")
    undo_value: Optional[Any] = Field(
        None,
        description=(
            "What the device last reported before the standing target was accepted — "
            "the value an operator's Undo writes back."
        ),
    )
    is_writable: bool = Field(False, description="Property accepts writes (has WRITE access bit).")
    is_persistent: bool = Field(
        False,
        description=(
            "Property is persisted to firmware NV (RW_NV). True values may be written to "
            "offline devices and replay on reconnect; False values must be written only "
            "while the device is online."
        ),
    )
    is_volatile: bool = Field(
        False,
        description=(
            "Property is VOLATILE — firmware excludes it from routine differential get "
            "responses, so the gateway must force-fetch it explicitly."
        ),
    )
    auto_captured: bool = Field(
        False,
        description=(
            "The desired value was taken from the device's own report at boot, not asked "
            "for by anyone. It still drives — a later device-side change is drift and the "
            "gateway re-enforces the captured value — but no operator is waiting on it, so "
            "a control must not present it as their standing intent. Identical to the field "
            "of the same name on PropertySyncInfo; the two reads carry one shape."
        ),
    )


class RefreshAdvancedValuesRequest(CamelModel):
    """Body for POST /advanced/refresh. Optional: no body reads the whole device."""

    targets: Optional[dict[str, list[str]]] = Field(
        None,
        description=(
            "Properties to read now, keyed feature_set -> [property_name, ...]. The device "
            "answers with exactly these, fresh and regardless of deadband, in one round trip; "
            "the rest of the response is the twin as it stood. Omit (or send empty) to read "
            "every property, which on a device many hops deep costs a full device payload through every hop."
        ),
    )


class AdvancedValuesResponse(CamelModel):
    """Response model for GET /advanced/values endpoint."""

    node_id: str = Field(..., description="Node identifier")
    online: bool = Field(..., description="Whether the node is online")
    quality: Quality = Field(
        "bad",
        description=(
            "How fresh the device evidence behind every block below is: 'good' when "
            "the device was heard within a poll interval, 'stale' when it is online but has gone "
            "quiet, 'bad' when it is offline or has never been heard. Stated once for the whole "
            "response because it is a fact about the device, not about any one property — a "
            "payload that repeated it beside each of the two hundred properties a node reports "
            "would be mostly that field."
        ),
    )
    values: dict[str, dict[str, PropertyValueInfo]] = Field(
        default_factory=dict,
        description="Property values keyed by feature_set -> property_name",
    )
    timestamp: datetime = Field(..., description="Response timestamp")


# ============================================================================
# Set Property Endpoint Models
# ============================================================================


class SetPropertyRequest(CamelModel):
    """Request model for PATCH /advanced/properties/{feature_set}/{property_name}."""

    value: Any = Field(..., description="The value to set for the property")


class SetPropertyResponse(CamelModel):
    """Response model for PATCH /advanced/properties/{feature_set}/{property_name}."""

    node_id: str = Field(..., description="Node identifier")
    feature_set: str = Field(..., description="Feature set name")
    property_name: str = Field(..., description="Property name")
    status: str = Field(..., description="Status: 'queued', 'failed', 'invalid', 'error'")
    message: str = Field(..., description="Human-readable status message")
    sync_state: Optional[dict[str, Any]] = Field(None, description="Sync state info if property was queued")
    # Populated only when status == "failed" (a write rejected because the device is offline). Uses
    # the same {"_node": [...]} slot as SetDevicePropertiesResponse so the UI
    # can reuse the same "device-state rejection" rendering path.
    failed_properties: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Errors keyed by property (or '_node' for device-state rejections)",
    )
    timestamp: datetime = Field(..., description="Response timestamp")
