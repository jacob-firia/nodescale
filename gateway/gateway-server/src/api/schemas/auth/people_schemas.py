# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The Users page, the welcome code and the password change, over HTTP.

No response carries a password, a hash or a code's hash. The one-time code
itself is in the response that issues it, once, and nowhere else.
"""

from typing import Literal

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel

RoleName = Literal["viewer", "operator", "owner"]


class PersonAgentKey(CamelModel):
    """A person's agent key as the Users page shows it."""

    state: Literal["active", "expired", "unused"] = Field(
        description="active; expired (past its expiry); unused (no exchange for 90 days)"
    )
    cap: Literal["viewer", "operator"] = Field(description="The highest role the key may act with")
    acting_role: Literal["viewer", "operator"] = Field(
        description="The lowest of the person's role now, the key's cap and operator"
    )
    created_at: str | None = None
    expires_at: str | None = None
    last_used: str | None = Field(default=None, description="The last exchange, rounded down to the hour")


class MyAgentKey(PersonAgentKey):
    """Your own agent key, as Connect an Agent shows it: never the key itself, which is shown once."""

    jti: str = Field(description="The key's id; send it back to rotate or turn off this key")


class NewAgentKey(MyAgentKey):
    """A key just made: the only response that carries the key itself."""

    token: str = Field(description="The agent key, shown once: the agent's host exchanges it for a session")
    server_name: str = Field(
        description="The name the pasted line adds this gateway under: the product's prefix and the site's name"
    )


class MakeAgentKeyRequest(CamelModel):
    cap: str = Field(
        default="viewer", description="The highest role the key may act with: viewer or operator, no higher than yours"
    )


class RotateAgentKeyRequest(CamelModel):
    jti: str = Field(description="The key being replaced, as your page last read it")


class AgentKeyTurnedOff(CamelModel):
    sessions_ended: int = Field(description="How many sessions the key had open")


class PersonPendingCode(CamelModel):
    """A one-time code the person has been given and not yet used."""

    purpose: Literal["invite", "reset"]
    expires_at: str | None = None


class Person(CamelModel):
    """One person who can sign in to this gateway."""

    username: str
    display_name: str = Field(description="Their name, or their username when they have none")
    role: RoleName
    password_set: bool = Field(description="False until an invited or reset person uses their code")
    pending_code: PersonPendingCode | None = None
    agent_key: PersonAgentKey | None = None
    version: str = Field(description="Send it back with a change; a change to a newer record is refused (409)")


class PeopleResponse(CamelModel):
    users: list[Person]


class AddPersonRequest(CamelModel):
    username: str = Field(description="Letters, digits, dots, dashes, underscores and @; up to 64")
    display_name: str = Field(description="The person's name, as the console shows it")
    role: RoleName = "viewer"


class ChangePersonRequest(CamelModel):
    """Either or both; a field left out is kept."""

    role: RoleName | None = None
    display_name: str | None = None


class IssuedCodeResponse(CamelModel):
    """A person and the one-time code to give them, shown only in this response."""

    user: Person
    code: str = Field(description="XXXX-XXXX-XXXX; works once, until expiresAt")
    expires_at: str


class PersonRemovedResponse(CamelModel):
    username: str
    sessions_ended: int
    signed_out: bool = Field(description="True when the caller removed themselves, and so was signed out")


class WelcomeRequest(CamelModel):
    """A one-time code and the password its holder chooses."""

    code: str = Field(description="The code; dashes, spaces and case are ignored")
    password: str
    confirm: str


class ChangePasswordRequest(CamelModel):
    current_password: str
    new_password: str


class PasswordChangedResponse(CamelModel):
    other_sessions_ended: int = Field(description="This browser stays signed in; the others were signed out")
