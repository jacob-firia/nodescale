# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Agent tokens over HTTP: revoking a signing key, and an agent's session."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel


class RevokeAgentKeyRequest(CamelModel):
    """Revoke every agent token one key signed. Naming the gateway's own agent key replaces it."""

    kid: str = Field(min_length=1, max_length=128, description="The key's id")


class RevokeAgentKeyResponse(CamelModel):
    """The outcome of revoking a key."""

    kid: str = Field(description="The key revoked")
    ended_jtis: list[str] = Field(description="The ids of the live tokens this gateway minted with it")
    sessions_ended: int = Field(description="Agent sessions that ended with it")
    new_kid: str | None = Field(default=None, description="The gateway's new agent key, when its own key was revoked")


class AgentSessionResponse(CamelModel):
    """The session an agent token maps to. The same token gives the same session until it ends."""

    session_id: str = Field(description="The session: send it as the session cookie")
    role: Literal["viewer", "operator"] = Field(description="The agent's role")
    auth_source: Literal["agent", "cloud-assert-agent", "agent-key"] = Field(
        description=(
            "agent-key for a person's agent key, cloud-assert-agent for a token a trusted cloud signed; "
            "agent is a gateway-minted token, which this gateway does not issue"
        )
    )
    expires_at: datetime = Field(description="When the session ends: when the token does")
