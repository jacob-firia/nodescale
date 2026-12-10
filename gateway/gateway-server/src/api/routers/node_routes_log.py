# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A node's tokenized log: the WARNING-and-above records the gateway read from its ring.

Mounted under ``nodes_router`` (prefix /api/v1/nodes). The records are
read by the mesh's log reader as polls go (``src/mesh/node_log_reader.py``);
these routes show what it kept, and ask for a read now.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends, Query

from src.api.authz.require import min_role
from src.api.dependencies.mesh_service_deps import get_mesh_service
from src.api.dependencies.node_log_deps import get_node_log
from src.core.auth.roles import Role
from src.core.devices.node_queries import get_config
from src.core.devices.schemas.node_log_schemas import (
    NODE_LOG_MAX_LIMIT,
    NodeLogReaderStatus,
    NodeLogRecord,
    NodeLogResponse,
)
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from src.mesh.service import MeshService

log = logging.getLogger(__name__)

router = APIRouter()


def _device_id(store: Any, node_id: str) -> str:
    config = get_config(store, node_id)
    if config is None or not config.device_id:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node '{node_id}' not found",
            type_uri="urn:problem-type:node-not-found",
        )
    return str(config.device_id)


def _when(epoch: float | None) -> datetime | None:
    return None if epoch is None else datetime.fromtimestamp(epoch, tz=UTC)


def _response(service: Any, reader: Any, device_id: str, limit: int) -> NodeLogResponse:
    records = [
        NodeLogRecord(
            ring_id=r.ring_id,
            seq=r.seq,
            level=r.level,
            source=r.source,
            uptime_ms=r.uptime_ms,
            time=_when(r.time),
            received_at=datetime.fromtimestamp(r.received_at, tz=UTC),
            text=r.text,
            token=r.token,
            args_hex=r.args_hex,
            truncated=r.truncated,
            lost_before=r.lost_before,
            alternatives=list(r.alternatives),
        )
        for r in service.read(device_id, limit=limit)
    ]
    status = NodeLogReaderStatus(**reader.status(device_id)) if reader is not None else None
    return NodeLogResponse(records=records, reader=status, formats=len(service.dictionary))


@router.get("/{node_id}/log", response_model=ApiResponse[NodeLogResponse], dependencies=[min_role(Role.OPERATOR)])
async def get_node_log_records(
    node_id: str,
    limit: int = Query(200, ge=1, le=NODE_LOG_MAX_LIMIT, description="Records to return, newest first"),
    node_log: tuple[Any, Any] = Depends(get_node_log),
    store: Any = Depends(get_store),
) -> ApiResponse[NodeLogResponse]:
    """The node's newest log records, newest first.

    Reading the log also has every poll of the node check it for a minute, so a
    screen that shows it sees a new record within a poll.
    """
    service, reader = node_log
    device_id = _device_id(store, node_id)
    if reader is not None:
        reader.watch(device_id)
    return envelope(_response(service, reader, device_id, limit))


@router.post(
    "/{node_id}/log/read", response_model=ApiResponse[NodeLogResponse], dependencies=[min_role(Role.OPERATOR)]
)
async def read_node_log_now(
    node_id: str,
    limit: int = Query(200, ge=1, le=NODE_LOG_MAX_LIMIT),
    node_log: tuple[Any, Any] = Depends(get_node_log),
    store: Any = Depends(get_store),
    mesh_service: MeshService = Depends(get_mesh_service),
) -> ApiResponse[NodeLogResponse]:
    """Poll the node now for its log's sequence, read what is new, and return the log.

    One ``lget`` at most, as on any poll: a long backlog arrives over the next
    polls while the log is watched.
    """
    service, reader = node_log
    device_id = _device_id(store, node_id)
    if reader is not None:
        reader.watch(device_id)
        reader.request_check(device_id)
    try:
        # The reader adds logSeq to this poll's targets (request_check above).
        await mesh_service.poll_node_and_wait(device_id)
    except Exception as e:  # noqa: BLE001 -- the stored log is still worth showing
        log.info("node log: read-now poll of %s failed: %s", device_id, type(e).__name__)
    return envelope(_response(service, reader, device_id, limit))
