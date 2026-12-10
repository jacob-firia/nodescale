# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""DeviceEvent dataclass — the audit substrate's canonical record.

Every device-affecting action emits one DeviceEvent. Operator commands,
system reactions, and sync events all land here with structured source
attribution.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from src.core.observability.use_cases.event_kind import EventKind, Outcome
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )


@dataclass(frozen=True, slots=True)
class DeviceEvent:
    """A record of a device-affecting action.

    Frozen so observers can pass them around safely. Slots to keep memory
    footprint small (rings hold up to 1000 of these).
    """

    # Identity
    event_id: UUID
    timestamp: datetime
    device_id: str

    # What happened
    event_kind: EventKind
    feature_set: str | None
    """None for broadcast events; otherwise the feature set name (e.g. envsns)."""

    property_name: str | None
    """None when event_kind doesn't reference a single property."""

    value: Any | None
    previous_value: Any | None

    # Why it happened
    source_kind: SourceKind
    source_subsystem: SourceSubsystem
    source_actor: str | None
    """Username for OPERATOR events; None otherwise."""

    # Linking
    request_id: str | None
    """Correlates DeviceEvents to a parent Command. None for sync events."""

    # Outcome
    outcome: Outcome
    message: str | None
    """Human-readable detail (error reason, drift summary)."""

    # Origin (operator attribution; None for system/sync events)
    client_ip: str | None = None
    """Client IP for OPERATOR events (X-Real-IP / X-Forwarded-For); None otherwise."""

    auth_source: str | None = None
    """How the operator authenticated: 'cloud' | 'session' | 'dev'; None otherwise."""
