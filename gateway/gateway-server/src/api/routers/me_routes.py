# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What any signed-in person does to their own account: change their password, and hold an agent key.

Every role, a viewer included: the change is to the caller's own record, never
to the gateway. A password change ends the caller's other password sessions and
keeps this one; their agent key keeps working.

An agent key is made, rotated and turned off only from a password session: an
agent never manages keys, its own or anyone's.
"""

import logging
from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from src.api.authz import require_role
from src.api.dependencies import gateway_label, get_gateway_serial_id, get_key_store
from src.api.dependencies.auth_deps import get_auth_manager, get_session_store
from src.api.schemas.auth.people_schemas import (
    AgentKeyTurnedOff,
    ChangePasswordRequest,
    MakeAgentKeyRequest,
    MyAgentKey,
    NewAgentKey,
    PasswordChangedResponse,
    RotateAgentKeyRequest,
)
from src.core.auth.agent_keys import ConsoleOnlyError
from src.core.auth.agent_server_name import agent_server_name
from src.core.auth.agent_tokens import AGENT_KEY_PURPOSE, mint_agent_key
from src.core.auth.people import PasswordSessionOnlyError
from src.core.auth.roles import Role
from src.core.auth.use_cases.auth_service import AuthManager
from src.core.shared.clock import get_clock
from src.infrastructure.auth.session_store import SessionStore
from src.infrastructure.config import get_settings
from src.infrastructure.response.envelope import ApiResponse, envelope

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/me", tags=["Users"])


@router.post("/password", response_model=ApiResponse[PasswordChangedResponse])
async def change_my_password(
    data: ChangePasswordRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_role(Role.VIEWER)),
    auth_mgr: AuthManager = Depends(get_auth_manager),
    sessions: SessionStore = Depends(get_session_store),
) -> ApiResponse[PasswordChangedResponse]:
    """Change your own password, given the current one; your other browsers are signed out."""
    if user.get("auth_source") != "session":
        raise PasswordSessionOnlyError
    ended = await auth_mgr.people.change_password(
        user.get("username", ""), data.current_password, data.new_password, sessions, request.cookies.get("session")
    )
    return envelope(PasswordChangedResponse(other_sessions_ended=ended))


def _password_session(user: dict[str, Any]) -> str:
    """The caller's username, when they signed in with their password; anything else is refused."""
    if user.get("auth_source") != "session":
        raise ConsoleOnlyError
    return str(user.get("username", ""))


def _minter(store: Any, serial: str) -> Any:
    def mint(username: str) -> Any:
        return mint_agent_key(
            store.signing_key(AGENT_KEY_PURPOSE), audience=serial, username=username, now=get_clock().now()
        )

    return mint


def _new_key(request: Request, view: dict[str, Any], key: str) -> NewAgentKey:
    """The answer that carries a new key, once, with the name its pasted line adds this gateway under."""
    name = agent_server_name(gateway_label(request.app), get_settings().AGENT_SERVER_PREFIX)
    return NewAgentKey.model_validate({**view, "token": key, "server_name": name})


@router.get("/agent-key", response_model=ApiResponse[MyAgentKey | None])
async def my_agent_key(
    user: dict[str, Any] = Depends(require_role(Role.VIEWER)),
    auth_mgr: AuthManager = Depends(get_auth_manager),
) -> ApiResponse[MyAgentKey | None]:
    """Your agent key: its state, cap and the role it acts at now, or null. Never the key itself."""
    view = auth_mgr.agent_keys.mine(user.get("username", ""))
    return envelope(MyAgentKey.model_validate(view) if view is not None else None)


@router.post("/agent-key", response_model=ApiResponse[NewAgentKey], status_code=201)
async def make_my_agent_key(
    data: MakeAgentKeyRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_role(Role.VIEWER)),
    auth_mgr: AuthManager = Depends(get_auth_manager),
    store: Any = Depends(get_key_store),
    serial: str = Depends(get_gateway_serial_id),
) -> ApiResponse[NewAgentKey]:
    """Make your agent key, capped at viewer or operator and no higher than your role; the key is shown once."""
    username = _password_session(user)
    view, key = await auth_mgr.agent_keys.create(username, data.cap, _minter(store, serial))
    log.info("Made an agent key: user=%s jti=%s cap=%s", username, view["jti"], view["cap"])
    return envelope(_new_key(request, view, key))


@router.post("/agent-key/rotate", response_model=ApiResponse[NewAgentKey])
async def rotate_my_agent_key(
    data: RotateAgentKeyRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_role(Role.VIEWER)),
    auth_mgr: AuthManager = Depends(get_auth_manager),
    sessions: SessionStore = Depends(get_session_store),
    store: Any = Depends(get_key_store),
    serial: str = Depends(get_gateway_serial_id),
) -> ApiResponse[NewAgentKey]:
    """Replace your agent key with a new one at the same cap; the old one, and its sessions, stop now."""
    username = _password_session(user)
    view, key = await auth_mgr.agent_keys.rotate(username, data.jti, _minter(store, serial), sessions)
    log.info("Rotated an agent key: user=%s old=%s new=%s", username, data.jti, view["jti"])
    return envelope(_new_key(request, view, key))


@router.delete("/agent-key", response_model=ApiResponse[AgentKeyTurnedOff])
async def turn_off_my_agent_key(
    jti: str = Query(description="The key being turned off, as your page last read it"),
    user: dict[str, Any] = Depends(require_role(Role.VIEWER)),
    auth_mgr: AuthManager = Depends(get_auth_manager),
    sessions: SessionStore = Depends(get_session_store),
) -> ApiResponse[AgentKeyTurnedOff]:
    """Turn off your agent key; its sessions end now."""
    username = _password_session(user)
    ended = await auth_mgr.agent_keys.turn_off(username, jti, sessions)
    log.info("Turned off an agent key: user=%s jti=%s", username, jti)
    return envelope(AgentKeyTurnedOff(sessions_ended=ended))
