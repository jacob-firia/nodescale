# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Ingestion handler that emits REPORTED_CHANGE DeviceEvents on every poll.

The decoded mesh messages go into ``DeviceEventRing``: every successful
poll produces one ``REPORTED_CHANGE`` ``DeviceEvent`` per feature set,
carrying the decoded wire payload. MCP ``buffer`` and ``stats`` tools query
this ring filtered by ``event_kind=REPORTED_CHANGE``.

The handler's callable matches the mesh observer signature
``(node, update_data)``, so ``MeshService.register_update_callback`` takes
it like any other update observer.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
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

    from src.core.observability.use_cases.device_event_ring import DeviceEventRing


def make_reported_change_handler(
    device_event_ring: DeviceEventRing,
) -> Callable[[Any, dict[str, Any]], None]:
    """Return a mesh-observer callable that emits REPORTED_CHANGE events.

    The returned callable matches the ``MeshService.register_update_callback``
    signature ``(node, update_data)``. For each feature set in ``update_data``
    it appends one ``REPORTED_CHANGE`` ``DeviceEvent`` carrying the full
    decoded feature-set dict as the event's ``value``, which downstream
    consumers (``buffer`` MCP tool, debugging UI) read.
    """

    def handler(node: Any, update_data: dict[str, Any]) -> None:
        if not update_data:
            return
        device_id = getattr(node, "mac", None)
        if device_id is None:
            return
        timestamp = now()
        for feature_set, props in update_data.items():
            # Skip malformed entries — defensive against any decoder change
            # that emits non-dict values for a feature set.
            if not isinstance(props, dict):
                continue
            device_event_ring.append(
                DeviceEvent(
                    event_id=uuid4(),
                    timestamp=timestamp,
                    device_id=device_id,
                    event_kind=EventKind.REPORTED_CHANGE,
                    feature_set=feature_set,
                    # property_name is None because each event captures a
                    # whole-feature-set snapshot — matching DiagBuffer's
                    # original shape. Use ``feature_set`` + ``value`` keys
                    # for property-level filtering downstream.
                    property_name=None,
                    value=props,
                    previous_value=None,
                    source_kind=SourceKind.SYNC,
                    source_subsystem=SourceSubsystem.POLL_OBSERVED,
                    source_actor=None,
                    request_id=None,
                    outcome=Outcome.OBSERVED,
                    message=None,
                )
            )

    return handler
