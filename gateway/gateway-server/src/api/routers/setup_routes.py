# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Claiming a gateway: the first owner, or owner recovery, with a one-time setup code.

The only two routes that answer before the gateway has an owner, so both are
in ``PUBLIC_PATHS``. The rules (one use, the wrong-code limit, recovery) are
in ``src.core.auth.first_owner``; these routes only carry them over HTTP and
sign the new owner in.
"""

import asyncio
import logging

from fastapi import APIRouter, Depends, Request, Response

from src.api.dependencies.auth_deps import get_auth_manager, get_session_store
from src.api.peer import peer_host
from src.api.routers.auth_routes import _set_session_cookie
from src.api.schemas.auth import SetupClaimRequest, SetupClaimResponse, SetupStatusResponse
from src.core.auth.use_cases.auth_service import AuthManager
from src.infrastructure.auth.session_store import SessionStore
from src.infrastructure.response.envelope import ApiResponse, envelope

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/setup", tags=["Authentication"])


@router.get("/status", response_model=ApiResponse[SetupStatusResponse])
async def setup_status(auth_mgr: AuthManager = Depends(get_auth_manager)) -> ApiResponse[SetupStatusResponse]:
    """Whether the gateway has an owner, and whether a recovery code waits to be used."""
    setup = auth_mgr.setup
    return envelope(SetupStatusResponse(claimed=setup.claimed(), recovery_pending=setup.recovery_pending()))


@router.post("/claim", response_model=ApiResponse[SetupClaimResponse])
async def claim(
    data: SetupClaimRequest,
    request: Request,
    response: Response,
    auth_mgr: AuthManager = Depends(get_auth_manager),
    sessions: SessionStore = Depends(get_session_store),
) -> ApiResponse[SetupClaimResponse]:
    """Make the named user an owner with the setup code, and sign them in."""
    # A refused claim raises a SetupError, which the gateway's problem handlers answer.
    # Wrong codes are counted per address, so one peer that guesses never locks out another.
    result = await auth_mgr.setup.claim(data.code, data.username, data.password, peer_host(request) or "unknown")
    if result.recovered:
        ended = sessions.end_all()
        log.warning("Owner recovered with a setup code: %s is an owner; %d session(s) ended", result.username, ended)
    else:
        log.warning("Gateway claimed: %s is its first owner", result.username)
    # The Argon2 check in a worker thread, as at sign-in, so the event loop keeps serving.
    user = await asyncio.to_thread(auth_mgr.verify_credentials, data.username, data.password)
    _set_session_cookie(request, response, sessions.create_session(user))
    return envelope(SetupClaimResponse(user=user, recovered=result.recovered))
