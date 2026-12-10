# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pydantic response schemas for /devices/{id}/events endpoints.

DeviceEventResponse mirrors the in-memory :py:class:`DeviceEvent` dataclass
from ``src.core.observability.use_cases.device_event`` one-to-one. The list
response wraps a page of events with cursor-friendly metadata.

Field names use snake_case in Python and are serialized to camelCase JSON
via :py:class:`CamelModel` so OpenAPI codegen on the frontend produces
camelCase TypeScript types without a hand-maintained mapping layer.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.core.observability.use_cases.event_kind import EventKind, Outcome
from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)
from src.core.shared.schemas.camel_model import CamelModel


class DeviceEventResponse(CamelModel):
    """One DeviceEvent as returned by the REST API."""

    event_id: str  # UUID stringified
    timestamp: datetime
    device_id: str
    event_kind: EventKind
    feature_set: str | None = None
    property_name: str | None = None
    value: Any | None = None
    previous_value: Any | None = None
    source_kind: SourceKind
    source_subsystem: SourceSubsystem
    source_actor: str | None = None
    request_id: str | None = None
    outcome: Outcome
    message: str | None = None


class DeviceEventListResponse(CamelModel):
    """A page of DeviceEvents plus cursor metadata."""

    items: list[DeviceEventResponse]
    total_count: int
    has_more: bool
