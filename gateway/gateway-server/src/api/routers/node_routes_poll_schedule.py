# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Live poll-schedule read for one node.

Mounted under the existing ``nodes_router`` (prefix /api/v1/nodes).

Serves the poll-loop facts that the view model deliberately cannot keep current.
The next-poll anchor is excluded from the view-model patch diff because it
advances every cycle -- including it would emit a patch per device per cycle for
a fleet whose state never changed. That exclusion is right, and it leaves any
reader extrapolating the countdown from a stale anchor. Extrapolation drifts:
the real cadence is the configured interval plus however long the previous sweep
took plus a wait for a concurrency slot, so a predicted "next poll" runs ahead of
the real one and has to be snapped back whenever a fresh anchor happens to
arrive.

This endpoint closes that gap without reopening the patch storm: one device, one
small payload, requested only while something is actually displaying it.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Optional

from fastapi import APIRouter, Depends

from src.api.authz.require import min_role
from src.api.dependencies.mesh_service_deps import get_mesh_service
from src.core.auth.roles import Role
from src.core.devices.node_queries import get_config
from src.core.devices.schemas.poll_schedule import NodePollSchedule
from src.core.shared.clock import now
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from src.mesh.service import MeshService

log = logging.getLogger(__name__)

router = APIRouter()


def _epoch_dt(ts: float | None) -> Optional[datetime]:
    """Epoch seconds -> aware UTC datetime, passing None (and 0) through."""
    return datetime.fromtimestamp(ts, tz=UTC) if ts else None


@router.get(
    "/{node_id}/poll-schedule",
    response_model=ApiResponse[NodePollSchedule],
    dependencies=[min_role(Role.VIEWER)],
)
async def get_node_poll_schedule(
    node_id: str,
    mesh: MeshService = Depends(get_mesh_service),
    store: Any = Depends(get_store),
) -> ApiResponse[NodePollSchedule]:
    """Snapshot the gateway's poll loop for one node.

    Every field is read in the same breath, so a display built from this cannot
    show its countdown and its miss count from two different moments.
    """
    cfg = get_config(store, node_id)
    if cfg is None:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node '{node_id}' not found",
            type_uri="urn:problem-type:node-not-found",
        )

    node = mesh.get_node(cfg.device_id)
    if node is None:
        # Configured but not registered with the mesh: a real state (a device
        # added but never discovered), not an error. Report an honest "nothing
        # is scheduled" rather than 404-ing a node that exists.
        return envelope(
            NodePollSchedule(
                server_now=now(),
                online=False,
                last_seen=None,
                next_poll_at=None,
                poll_interval_sec=None,
                failed_polls=0,
                max_failed_polls=0,
                attempt_in_flight=False,
                attempt_deadline_at=None,
            )
        )

    return envelope(
        NodePollSchedule(
            server_now=now(),
            online=node.online,
            last_seen=_epoch_dt(node.last_response_time),
            next_poll_at=_epoch_dt(node.next_poll_at),
            poll_interval_sec=node.effective_poll_interval_sec or None,
            failed_polls=node.failed_polls,
            max_failed_polls=node.max_failed_polls,
            attempt_in_flight=node.attempt_in_flight,
            attempt_deadline_at=_epoch_dt(node.attempt_deadline_at),
        )
    )
