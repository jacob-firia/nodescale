# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""RecordingSyncEventPort — test double that captures emissions for assertion.

Use in unit tests for PSM emission sites and the SyncEventPortAdapter.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.core.observability.use_cases.event_kind import EventKind, Outcome
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )


class RecordingSyncEventPort:
    """Captures every emit() call as a dict for test assertions."""

    def __init__(self) -> None:
        self.emitted: list[dict[str, Any]] = []

    def emit(
        self,
        *,
        device_id: str,
        event_kind: EventKind,
        feature_set: str,
        property_name: str,
        value: Any | None,
        previous_value: Any | None,
        source_kind: SourceKind,
        source_subsystem: SourceSubsystem,
        source_actor: str | None,
        request_id: str | None,
        outcome: Outcome,
        message: str | None = None,
        client_ip: str | None = None,
        auth_source: str | None = None,
    ) -> None:
        self.emitted.append(
            {
                "device_id": device_id,
                "event_kind": event_kind,
                "feature_set": feature_set,
                "property_name": property_name,
                "value": value,
                "previous_value": previous_value,
                "source_kind": source_kind,
                "source_subsystem": source_subsystem,
                "source_actor": source_actor,
                "request_id": request_id,
                "outcome": outcome,
                "message": message,
                "client_ip": client_ip,
                "auth_source": auth_source,
            }
        )

    def clear(self) -> None:
        self.emitted.clear()
