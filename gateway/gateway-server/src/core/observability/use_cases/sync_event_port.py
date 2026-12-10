# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""SyncEventPort — the protocol PropertySyncManager emits transitions through.

PSM-only. Property-level events (COMMAND_ISSUED, PROPERTY_SENT, PROPERTY_SYNCED,
PROPERTY_ERROR, PROPERTY_OFFLINE_QUEUED, REPORTED_DRIFT, NV_AUTO_CAPTURE,
OFFLINE_REQUEUE). Broadcast / ingestion / cancellation events emit directly
to the ring via a different API.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

if TYPE_CHECKING:
    from src.core.observability.use_cases.event_kind import EventKind, Outcome
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )


@runtime_checkable
class SyncEventPort(Protocol):
    """Emission port for PSM state transitions."""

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
        client_ip: str | None = None,
        auth_source: str | None = None,
        outcome: Outcome,
        message: str | None = None,
    ) -> None:
        """Emit one DeviceEvent. Implementations must not raise."""
        ...


class NoopSyncEventPort:
    """Default no-op implementation. Used when emission is disabled."""

    def emit(self, **_kwargs: Any) -> None:
        return None
