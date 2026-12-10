# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI router for per-device event log and diagnostic endpoints."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Optional

from fastapi import APIRouter, Depends, Query

from src.api.authz.require import min_role
from src.core.auth.roles import Role

if TYPE_CHECKING:
    from src.core.observability.use_cases.event_log import DeviceEventLog
    from src.infrastructure.store.store import Store

from src.api.dependencies import get_mesh_service
from src.api.dependencies.event_log_deps import get_device_event_log
from src.api.schemas.dev import ForceReadRequest, ForceReadResponse
from src.api.schemas.observability.event_log_schemas import (
    DeviceEventLogResponse,
    EventLogEntryResponse,
    NvConfigResponse,
)
from src.core.devices.node_queries import get_config
from src.core.devices.records import PropertySyncSnapshot
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.response.json_safe import json_safe_value
from src.infrastructure.store import get_store

log = logging.getLogger(__name__)

router = APIRouter(tags=["Event Log"])


@router.get(
    "/{node_id}/event-log", response_model=ApiResponse[DeviceEventLogResponse], dependencies=[min_role(Role.VIEWER)]
)
async def get_event_log(
    node_id: str,
    limit: int = Query(default=1000, ge=1, le=1000),
    event_type: Optional[str] = Query(default=None),
    store: Store = Depends(get_store),
    event_log: DeviceEventLog = Depends(get_device_event_log),
) -> ApiResponse[DeviceEventLogResponse]:
    """Get the event log for a device.

    Returns reported property diffs and commands sent, in chronological
    order (oldest first). The frontend renders newest at the bottom.
    """
    config = get_config(store, node_id)
    if not config:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node '{node_id}' not found",
            type_uri="urn:problem-type:node-not-found",
        )

    events = event_log.get_device_events(
        config.device_id,
        limit=limit,
        event_type=event_type,
    )

    # get_device_events returns newest-first; reverse for chronological
    events_chrono = list(reversed(events))

    return envelope(
        DeviceEventLogResponse(
            events=[
                EventLogEntryResponse(
                    timestamp=datetime.fromtimestamp(e.timestamp, tz=UTC),
                    event_type=e.event_type,
                    feature_set=e.feature_set,
                    # A reported_diff may carry a BYTE_STRING value (e.g. a trace buffer)
                    # as raw bytes, which Pydantic cannot JSON-serialize — base64 it.
                    properties=json_safe_value(e.properties),
                    previous_properties=json_safe_value(e.previous_properties),
                    source=e.source,
                )
                for e in events_chrono
            ],
            total_count=len(events),
        )
    )


@router.get(
    "/{node_id}/nv-config", response_model=ApiResponse[NvConfigResponse], dependencies=[min_role(Role.VIEWER)]
)
async def get_nv_config(
    node_id: str,
    store: Store = Depends(get_store),
) -> ApiResponse[NvConfigResponse]:
    """Get the stored non-volatile configuration for a device.

    Returns the NV properties persisted in the gateway database that survive
    gateway restarts, split into the operator's standing targets (``desired``)
    and the device's last reports (``reported``). ``nvConfig`` repeats the
    reported side for callers that predate the split.
    """
    config = get_config(store, node_id)
    if not config:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node '{node_id}' not found",
            type_uri="urn:problem-type:node-not-found",
        )

    snapshot = store.get(PropertySyncSnapshot, node_id)
    desired = snapshot.desired_config() if snapshot is not None else {}
    reported = snapshot.reported_config() if snapshot is not None else {}

    return envelope(
        NvConfigResponse(
            node_id=node_id,
            nv_config=reported,
            desired=desired,
            reported=reported,
            timestamp=datetime.now(UTC),
        )
    )


@router.post(
    "/{node_id}/force-read", response_model=ApiResponse[ForceReadResponse], dependencies=[min_role(Role.OPERATOR)]
)
async def force_read(
    node_id: str,
    request_body: ForceReadRequest,
    store: Store = Depends(get_store),
    mesh_service: Any = Depends(get_mesh_service),
) -> ApiResponse[ForceReadResponse]:
    """Enqueue a force-report for the next poll of this node.

    Bypasses the firmware deadband for the specified properties on one poll
    cycle. Targets are ``{feature_name: [property_name, ...]}``.
    """
    config = get_config(store, node_id)
    if not config:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node '{node_id}' not found",
            type_uri="urn:problem-type:node-not-found",
        )
    mac = config.device_id
    if not mesh_service.enqueue_force_read(mac, request_body.targets):
        return envelope(
            ForceReadResponse(
                mac=mac,
                queued={},
                message="OnDemandReadQueue not configured on this gateway",
            )
        )
    log.info("force-read queued for %s: %s", mac, request_body.targets)
    return envelope(
        ForceReadResponse(
            mac=mac,
            queued=request_body.targets,
            message="Queued; will be force-reported on the next poll cycle.",
        )
    )
