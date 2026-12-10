# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Authentication Pydantic schemas."""

from typing import Any, Literal

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel


class LoginResponse(CamelModel):
    """Login response schema."""

    message: str
    user: dict[str, Any] = Field(description="User info (username, role, is_admin)")


class LogoutResponse(CamelModel):
    """Logout response schema."""

    message: str


class CurrentUserResponse(CamelModel):
    """Current user response schema."""

    username: str
    is_admin: bool = Field(description="Always role == 'owner'; kept for older clients")
    display_name: str
    role: Literal["owner", "operator", "viewer"] = Field(
        description="The user's gateway role: viewer, operator or owner"
    )
    can: list[str] = Field(
        default_factory=list,
        description='Every operation the role may call, as "METHOD /path", from the routes\' declared roles',
    )


class AssertionRedeemResponse(CamelModel):
    """Result of redeeming a cloud-signed assertion for a session."""

    message: str
    user: dict[str, Any] = Field(description="Session user (username, role, is_admin, auth_source)")
    #: Returned in the body as well as the cookie, because the caller is often
    #: curl in an SSH session where a cookie jar is more friction than it is
    #: worth. It is the same session id the cookie carries — not a second
    #: credential.
    session_id: str
    expires_at: str


class SetupStatusResponse(CamelModel):
    """Whether the gateway has been claimed."""

    claimed: bool = Field(description="Whether any user is an owner. False: the console asks for the setup code")
    recovery_pending: bool = Field(
        description="An owner exists and a recovery code issued on the gateway waits to be used"
    )


class SetupClaimRequest(CamelModel):
    """A setup code issued on the gateway, and the owner to create or recover."""

    code: str = Field(description="The setup code; dashes, spaces and case are ignored")
    username: str
    password: str


class SetupClaimResponse(CamelModel):
    """The new owner, signed in."""

    user: dict[str, Any] = Field(description="Session user (username, role, is_admin)")
    recovered: bool = Field(description="True when the code was a recovery code and every other session was ended")
