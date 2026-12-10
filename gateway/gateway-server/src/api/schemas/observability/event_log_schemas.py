# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pydantic response models for the device event log API.

The ``DeviceEvent`` entity in ``src/core/observability`` ships its own
``DeviceEventResponse`` schema with a richer shape (event kind, source
attribution, outcome). To keep the two surfaces clearly separated at the
OpenAPI level, and to leave that type the natural ``DeviceEventResponse``
name in generated code, the event-log row here is ``EventLogEntryResponse``.
"""

from datetime import datetime
from typing import Any, Optional

from src.core.shared.schemas.camel_model import CamelModel


class EventLogEntryResponse(CamelModel):
    """A single row in the legacy device event log."""

    timestamp: datetime
    event_type: str
    feature_set: str
    properties: dict[str, Any]
    previous_properties: Optional[dict[str, Any]] = None
    source: Optional[str] = None


class DeviceEventLogResponse(CamelModel):
    """Response for the device event log endpoint."""

    events: list[EventLogEntryResponse]
    total_count: int


class NvConfigResponse(CamelModel):
    """Stored non-volatile configuration for a device.

    Desired and reported are reported separately because they answer different
    questions: a value is either an operator's standing target or the device's
    own last report, and anyone debugging "why does this device have this value"
    needs to know which.
    """

    node_id: str
    nv_config: dict[str, dict[str, Any]]
    """Deprecated alias for ``reported``, kept while callers migrate."""
    desired: dict[str, dict[str, Any]] = {}  # noqa: RUF012 -- a pydantic field; each instance gets a copy
    """What the gateway is trying to make true on this device."""
    reported: dict[str, dict[str, Any]] = {}  # noqa: RUF012 -- a pydantic field; each instance gets a copy
    """What the device last told the gateway."""
    timestamp: datetime
