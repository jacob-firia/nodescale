# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Agent tokens: an owner revokes the key that signed them.

Agents sign in with a person's agent key (``/api/v1/me/agent-key``) or a token
a trusted cloud signed; the gateway mints no agent tokens of its own. What is
left here is the owner's way to stop a signing key: a trusted cloud's, or the
gateway's own agent key, which signs every person's agent key.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request

from src.api.authz import Role, min_role
from src.api.dependencies import (
    get_agent_token_registry,
    get_key_store,
    get_session_store,
)
from src.api.schemas.auth.agent_token_schemas import RevokeAgentKeyRequest, RevokeAgentKeyResponse
from src.core.auth.agent_keys import AUTH_SOURCE_AGENT_KEY
from src.core.auth.agent_tokens import AGENT_KEY_PURPOSE, AUTH_SOURCE_CLOUD_AGENT
from src.core.auth.ports import AgentTokenRegistryPort, SessionStorePort  # noqa: TC001
from src.infrastructure.response.envelope import ApiResponse, envelope

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/agent-tokens", tags=["Agent tokens"])

# "agent" is the source of a session opened by a token this gateway once minted:
# none opens now, but one opened before the upgrade ends here too.
_AGENT_SOURCES = frozenset({"agent", AUTH_SOURCE_CLOUD_AGENT, AUTH_SOURCE_AGENT_KEY})


@router.post("/revoke-key", response_model=ApiResponse[RevokeAgentKeyResponse], dependencies=[min_role(Role.OWNER)])
async def revoke_key(
    data: RevokeAgentKeyRequest,
    request: Request,
    store: Any = Depends(get_key_store),
    registry: AgentTokenRegistryPort = Depends(get_agent_token_registry),
    sessions: SessionStorePort = Depends(get_session_store),
) -> ApiResponse[RevokeAgentKeyResponse]:
    """Revoke every agent token one key signed. Naming the gateway's own agent key replaces it with a new one.

    Replacing the gateway's own agent key also turns off every person's agent key, since it signed
    them all: each person then has no key and can make a new one. Every session the revoked key's
    tokens and keys opened ends at once.
    """
    registry.revoke_key(data.kid)
    new_kid = None
    own = store.existing_key(AGENT_KEY_PURPOSE)
    if own is not None and own.kid == data.kid:
        new_kid = store.rotate(AGENT_KEY_PURPOSE).kid
        auth_manager = getattr(request.app.state, "auth_manager", None)
        if auth_manager is not None:
            turned_off = await auth_manager.agent_keys.turn_off_signed_by(data.kid)
            log.warning("Turned off %d person's agent key(s) signed by %s", turned_off, data.kid)
    ended = sessions.delete_sessions(
        lambda user: user.get("auth_source") in _AGENT_SOURCES and user.get("assertion_kid") == data.kid
    )
    log.warning("Revoked agent key %s: %d session(s) ended", data.kid, ended)
    # The gateway mints no tokens, so it holds no list of them to end: ended_jtis is always empty.
    return envelope(RevokeAgentKeyResponse(kid=data.kid, ended_jtis=[], sessions_ended=ended, new_kid=new_kid))
