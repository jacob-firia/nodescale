# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The Users page: an owner lists, adds, changes, resets and removes the people who sign in.

Owner only. Every write is one locked change of the users file, refused (409)
when it would leave the gateway without an owner or when the person changed
since the owner's list was read (the ``version`` the list gave). The rules are
in ``src.core.auth.use_cases.people_service``; these routes carry them over HTTP.
"""

from typing import Any

from fastapi import APIRouter, Depends, Query, Response, status

from src.api.authz import min_role, require_role
from src.api.dependencies.auth_deps import get_auth_manager, get_session_store
from src.api.schemas.auth.people_schemas import (
    AddPersonRequest,
    AgentKeyTurnedOff,
    ChangePersonRequest,
    IssuedCodeResponse,
    PeopleResponse,
    Person,
    PersonRemovedResponse,
)
from src.core.auth.roles import Role
from src.core.auth.use_cases.auth_service import AuthManager
from src.infrastructure.auth.session_store import SessionStore
from src.infrastructure.response.envelope import ApiResponse, envelope

router = APIRouter(prefix="/api/v1/users", tags=["Users"])

VERSION = Query(description="The person's version from the list; a newer record refuses the change (409)")


@router.get("", response_model=ApiResponse[PeopleResponse], dependencies=[min_role(Role.OWNER)])
async def list_people(auth_mgr: AuthManager = Depends(get_auth_manager)) -> ApiResponse[PeopleResponse]:
    """Everyone who can sign in, with their role, pending code and agent key."""
    return envelope(PeopleResponse.model_validate({"users": auth_mgr.people.people()}))


@router.post(
    "",
    response_model=ApiResponse[IssuedCodeResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=[min_role(Role.OWNER)],
)
async def add_person(
    data: AddPersonRequest, auth_mgr: AuthManager = Depends(get_auth_manager)
) -> ApiResponse[IssuedCodeResponse]:
    """Add a person with no password; the response carries their invite code, once."""
    person, code, expires_at = await auth_mgr.people.add(data.username, data.display_name, data.role)
    return envelope(IssuedCodeResponse.model_validate({"user": person, "code": code, "expires_at": expires_at}))


@router.patch("/{username}", response_model=ApiResponse[Person], dependencies=[min_role(Role.OWNER)])
async def change_person(
    username: str,
    data: ChangePersonRequest,
    version: str = VERSION,
    auth_mgr: AuthManager = Depends(get_auth_manager),
) -> ApiResponse[Person]:
    """Change a person's role or name. Demoting the only owner, yourself included, is refused."""
    person = await auth_mgr.people.change(username, version, role=data.role, display_name=data.display_name)
    return envelope(Person.model_validate(person))


@router.delete("/{username}", response_model=ApiResponse[PersonRemovedResponse])
async def remove_person(
    username: str,
    response: Response,
    version: str = VERSION,
    user: dict[str, Any] = Depends(require_role(Role.OWNER)),
    auth_mgr: AuthManager = Depends(get_auth_manager),
    sessions: SessionStore = Depends(get_session_store),
) -> ApiResponse[PersonRemovedResponse]:
    """Remove a person, withdraw their code and end their sessions; removing yourself signs you out."""
    ended = await auth_mgr.people.remove(username, version, sessions)
    signed_out = user.get("username") == username
    if signed_out:
        response.delete_cookie(key="session")
    return envelope(PersonRemovedResponse(username=username, sessions_ended=ended, signed_out=signed_out))


@router.post("/{username}/reset", response_model=ApiResponse[IssuedCodeResponse])
async def reset_person(
    username: str,
    version: str = VERSION,
    user: dict[str, Any] = Depends(require_role(Role.OWNER)),
    auth_mgr: AuthManager = Depends(get_auth_manager),
    sessions: SessionStore = Depends(get_session_store),
) -> ApiResponse[IssuedCodeResponse]:
    """Clear someone else's password and end their password sessions; the response carries their code, once."""
    person, code, expires_at = await auth_mgr.people.reset(username, version, user.get("username", ""), sessions)
    return envelope(IssuedCodeResponse.model_validate({"user": person, "code": code, "expires_at": expires_at}))


@router.delete(
    "/{username}/agent-key", response_model=ApiResponse[AgentKeyTurnedOff], dependencies=[min_role(Role.OWNER)]
)
async def turn_off_agent_key(
    username: str,
    auth_mgr: AuthManager = Depends(get_auth_manager),
    sessions: SessionStore = Depends(get_session_store),
) -> ApiResponse[AgentKeyTurnedOff]:
    """Turn off someone's agent key, whatever its state: its sessions end now, and they can make a new one."""
    ended = await auth_mgr.agent_keys.turn_off_for(username, sessions)
    return envelope(AgentKeyTurnedOff(sessions_ended=ended))
