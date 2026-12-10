# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Ingestion handler emitting FORCE_READ_RETURNED DeviceEvents.

When a poll carried drained on-demand targets (a force-read), record
the targeted properties' returned values — including values that did NOT
change (invisible to REPORTED_CHANGE) — plus the enqueue→response latency.
This is the wire-level record ``commission-trace`` stitches into its
timeline, and the "verdict read confirmed rest" breadcrumb for the
verification redesign.

Unlike ``reported_change_handler`` (a mesh observer), this is a
**DeviceHandler** — signature ``(store, result)`` per
``poll_orchestration.DeviceHandler`` — because the drained-batch metadata
travels on ``PollResult``, not on the raw mesh update.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

from src.core.observability.use_cases.device_event import DeviceEvent
from src.core.observability.use_cases.event_kind import EventKind, Outcome
from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)
from src.core.shared.clock import now

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import StorePort
    from src.core.observability.use_cases.device_event_ring import DeviceEventRing


def make_force_read_event_handler(
    device_event_ring: DeviceEventRing,
) -> Callable[[StorePort, PollResult], None]:
    """Return a DeviceHandler that records drained force-read batches."""

    def handler(_store: StorePort, result: PollResult) -> None:
        if not result.forced_targets or not result.success:
            return
        raw = result.raw_data or {}
        timestamp = now()
        latency = (
            f"latency_ms={result.forced_latency_ms:.1f}"
            if result.forced_latency_ms is not None
            else "latency_ms=unknown"
        )
        for feature_set, prop_names in result.forced_targets.items():
            feature_data = raw.get(feature_set)
            values = (
                {p: feature_data[p] for p in prop_names if p in feature_data} if isinstance(feature_data, dict) else {}
            )
            absent = [p for p in prop_names if not isinstance(feature_data, dict) or p not in feature_data]
            message = latency if not absent else f"{latency} absent={','.join(absent)}"
            device_event_ring.append(
                DeviceEvent(
                    event_id=uuid4(),
                    timestamp=timestamp,
                    device_id=result.device_id,
                    event_kind=EventKind.FORCE_READ_RETURNED,
                    feature_set=feature_set,
                    property_name=None,
                    value=values,
                    previous_value=None,
                    source_kind=SourceKind.SYNC,
                    source_subsystem=SourceSubsystem.POLL_OBSERVED,
                    source_actor=None,
                    request_id=None,
                    outcome=Outcome.OBSERVED,
                    message=message,
                )
            )

    return handler
