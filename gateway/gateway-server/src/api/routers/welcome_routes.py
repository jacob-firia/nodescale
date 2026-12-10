# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A person an owner added or reset sets their password with the one-time code, and is signed in.

Public: whoever holds the code has no password yet, so the route is in
``PUBLIC_PATHS``. The code names the person, so no username is asked for. A
wrong, used, replaced or expired code answers 401 with one text; an address
that has sent five wrong codes in a minute is refused (429) even the right code,
by a limit of its own that never touches the setup claim's.
"""

from fastapi import APIRouter, Depends, Request, Response

from src.api.dependencies.auth_deps import get_auth_manager, get_session_store
from src.api.peer import peer_host
from src.api.routers.auth_routes import _set_session_cookie
from src.api.schemas.auth import LoginResponse
from src.api.schemas.auth.people_schemas import WelcomeRequest
from src.core.auth.use_cases.auth_service import AuthManager
from src.infrastructure.auth.session_store import SessionStore
from src.infrastructure.response.envelope import ApiResponse, envelope

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


@router.post("/welcome", response_model=ApiResponse[LoginResponse])
async def welcome(
    data: WelcomeRequest,
    request: Request,
    response: Response,
    auth_mgr: AuthManager = Depends(get_auth_manager),
    sessions: SessionStore = Depends(get_session_store),
) -> ApiResponse[LoginResponse]:
    """Set your password with the code an owner gave you, and sign in."""
    address = peer_host(request) or "unknown"
    username = await auth_mgr.people.welcome(data.code, data.password, data.confirm, address, sessions)
    user = auth_mgr.session_user(username)
    _set_session_cookie(request, response, sessions.create_session(user))
    return envelope(LoginResponse(message="Login successful", user=user))
