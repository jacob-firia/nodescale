# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The cloud's request to resend the alarm state, passed on by the management sidecar.

The cloud never opens a connection to a gateway. When its alarm list for this
gateway falls short of the gateway's own count, it puts a ``resync_request`` in
its reply to the heartbeat; the same-host management sidecar posts that object
here unchanged. The sidecar holds no session, so the path is in ``PUBLIC_PATHS``
and the router is source-guarded by ``require_loopback``, like the other
internal routes.

Deliberately not part of ``register_diag_routes``: that mounts every route on
the admin ``/api/v1/diag`` lane too, and this is an action for one on-box
caller, not a diagnostic read.

**The handler must stay ``async def`` and must not await the resend.** FastAPI
runs a plain ``def`` handler in a worker thread. The resend writes every open
alarm and then the counted set in one synchronous block on the event loop's
thread, which is what keeps their ``seq`` values unbroken and every live alarm
line out from between them.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from src.api.dependencies.internal_deps import get_alarm_resender, require_loopback
from src.api.schemas.internal_resync_requests import ResyncRequest, ResyncResult
from src.infrastructure.response.envelope import ApiResponse, envelope

router = APIRouter(
    prefix="/api/internal",
    include_in_schema=False,
    dependencies=[Depends(require_loopback)],
)


@router.post("/resync", response_model=ApiResponse[ResyncResult])
async def post_resync(
    body: ResyncRequest,
    resender: Any = Depends(get_alarm_resender),
) -> ApiResponse[ResyncResult]:
    result = resender.handle_request(body.id, body.domains)
    return envelope(ResyncResult(**result))
