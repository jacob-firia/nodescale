# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Agent sign-in: tokens of purpose ``mcp``, scoped to the agent lane.

An agent (an AI assistant's tool server) signs in to a gateway with one of two
credentials, both compact JWS in the same format as a cloud session assertion
and checked by the same verifier:

- a person's **agent key**, which the gateway signs with its own agent key
  (``mint_agent_key``); the account decides what it may do, at every request;
- an **agent token** a cloud the gateway trusts signed, checked by this lane's
  policy:

- its ``purpose`` is ``mcp``, so the web login, which refuses every purpose,
  never turns it into a browser session, and no other service accepts it;
- its ``kind`` is ``agent`` and its ``role`` is viewer or operator, never
  owner: an agent may read, or act as an operator, but never manage users or
  keys. A token with no ``role`` (a cloud's purpose tokens carry none) is a
  viewer's;
- its lifetime is set by the cloud that issues it, and the verifier only caps
  it, as it caps every token;
- its ``jti`` is not revoked, nor the key that signed it;
- an ``act`` claim, if present, is ``{"sub": <who acts>}`` (RFC 8693's actor
  claim): a cloud that reaches the gateway for a person names itself there, and
  every audit line then reads ``<subject> via <actor>``.

A live token is used again and again (the agent's host presents it on every
request), so its ``jti`` is not single-use as an assertion's is: it maps to one
derived session instead.

The gateway itself once minted agent tokens too, for a fixed role and up to
eight hours, acting as no one. It mints none now, and one presented after the
upgrade is refused, once its signature checks, with words that send its holder
to make an agent key (``AgentKeyRefused("old")``).
"""

from __future__ import annotations

import base64
import json
import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Protocol

from src.core.auth.agent_keys import KEY_LIFETIME, AgentKeyRefused
from src.core.auth.assertion_verifier import (
    AGENT_KEY_KIND,
    ASSERTION_ALG,
    DEFAULT_LEEWAY_SECONDS,
    SignedClaims,
    verify_signed_claims,
)
from src.core.auth.exceptions.auth_exceptions import AssertionExpiredException, AssertionInvalidException
from src.core.auth.roles import Role

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.auth.ports import TrustAnchor

#: The purpose claim that scopes a token to the agent lane.
MCP_PURPOSE = "mcp"

#: The roles an agent token may carry. Never owner.
AGENT_ROLES = frozenset({Role.VIEWER, Role.OPERATOR})

#: The key store purpose of the gateway's key that signs agent keys.
AGENT_KEY_PURPOSE = "agent"

#: The issuer this gateway's own keys sign as.
GATEWAY_ISSUER = "nodescale-gateway"

#: The ``kind`` of an agent token: a trusted cloud's, or one this gateway once minted.
AGENT_KIND = "agent"

#: The auth source a cloud agent token's session records, so every audit line names the lane.
AUTH_SOURCE_CLOUD_AGENT = "cloud-assert-agent"

#: An ``act`` claim's ``sub``: printable, at most 128 characters, so it can sit in a log line.
_ACT_SUB = re.compile(r"^[\x21-\x7e][\x20-\x7e]{0,127}$")


class AgentSigningKey(Protocol):
    """The gateway's own key for agent keys."""

    @property
    def kid(self) -> str: ...

    @property
    def issuer(self) -> str: ...

    def sign(self, message: bytes) -> bytes: ...


@dataclass(frozen=True)
class VerifiedAgentToken:
    """An agent token that passed the signature, the claims and this lane's policy."""

    subject: str
    role: Role
    jti: str
    kid: str
    issuer: str
    expires_at: int
    auth_source: str
    label: str | None
    act: str | None = None

    @property
    def actor(self) -> str:
        """Who the audit lines name: the subject, and the party acting for it when the token names one."""
        return f"{self.subject} via {self.act}" if self.act else self.subject


@dataclass(frozen=True)
class VerifiedAgentKey:
    """A person's agent key that passed its signature and claims; whether it still works is the account's say."""

    username: str
    jti: str
    kid: str
    expires_at: int


@dataclass(frozen=True)
class NewAgentKey:
    """A freshly signed agent key: the only time the key itself exists in the gateway."""

    token: str
    jti: str
    kid: str
    created_at: datetime


def _act(claims: Mapping[str, object]) -> str | None:
    """The ``act`` claim's ``sub``, or None without the claim; a malformed claim is refused, never dropped."""
    act = claims.get("act")
    if act is None:
        return None
    sub = act.get("sub") if isinstance(act, Mapping) else None
    if not isinstance(sub, str) or not _ACT_SUB.match(sub):
        raise AssertionInvalidException("token 'act' claim must be {\"sub\": <who acts>}, printable, at most 128 long")
    return sub


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _segment(value: Mapping[str, object]) -> str:
    return _b64url(json.dumps(value, separators=(",", ":"), sort_keys=True).encode("utf-8"))


def mint_agent_key(key: AgentSigningKey, *, audience: str, username: str, now: datetime) -> NewAgentKey:
    """Sign a person's agent key for this gateway: a year long, no role (the account's is read live)."""
    created = now.astimezone(UTC).replace(microsecond=0)
    issued_at = int(created.timestamp())
    jti = secrets.token_urlsafe(16)
    claims = {
        "iss": key.issuer,
        "aud": audience,
        "sub": username,
        "jti": jti,
        "iat": issued_at,
        "exp": issued_at + int(KEY_LIFETIME.total_seconds()),
        "purpose": MCP_PURPOSE,
        "kind": AGENT_KEY_KIND,
    }
    signing_input = f"{_segment({'alg': ASSERTION_ALG, 'kid': key.kid, 'typ': 'JWT'})}.{_segment(claims)}"
    token = f"{signing_input}.{_b64url(key.sign(signing_input.encode('ascii')))}"
    return NewAgentKey(token=token, jti=jti, kid=key.kid, created_at=created)


def verify_agent_credential(
    token: str,
    trusted_keys: Mapping[str, TrustAnchor],
    expected_audience: str,
    *,
    own_kid: str | None,
    gateway_issuer: str = GATEWAY_ISSUER,
    now: Callable[[], datetime] | None = None,
    leeway_seconds: int = DEFAULT_LEEWAY_SECONDS,
) -> VerifiedAgentToken | VerifiedAgentKey:
    """Verify what an agent's host presents: a person's agent key, or a trusted cloud's agent token.

    The signature is checked first, by ``verify_signed_claims``, which honours an
    ``agent-key`` only under *own_kid* (the gateway's own agent key). Whether a
    key still works (its account, its record, its idling) is the caller's check.

    An agent token signed as this gateway (*gateway_issuer*) is one the gateway
    minted before agent keys replaced them. It is refused once its signature
    checks, expired or not: an old token is past its eight hours by the time
    anyone pastes it again, and its holder needs to hear what to do, not that a
    clock ran out.

    Raises:
        AgentKeyRefused: ``old``, for an agent token this gateway minted.
        AssertionExpiredException: Outside the validity window.
        AssertionInvalidException: Anything else.
    """
    try:
        signed = verify_signed_claims(
            token, trusted_keys, expected_audience, now=now, leeway_seconds=leeway_seconds, own_agent_kid=own_kid
        )
    except AssertionExpiredException as expired:
        if expired.kind == AGENT_KIND and expired.issuer == gateway_issuer:
            raise AgentKeyRefused("old") from None
        raise
    if signed.claims.get("kind") == AGENT_KIND and signed.issuer == gateway_issuer:
        raise AgentKeyRefused("old")
    if signed.claims.get("kind") == AGENT_KEY_KIND:
        _check_purpose(signed)
        if "role" in signed.claims:
            raise AssertionInvalidException("an agent key carries no role: the account's role is read at each request")
        return VerifiedAgentKey(username=signed.subject, jti=signed.jti, kid=signed.kid, expires_at=signed.expires_at)
    return _agent_policy(signed)


def _check_purpose(signed: SignedClaims) -> None:
    if signed.claims.get("purpose") != MCP_PURPOSE:
        raise AssertionInvalidException(f"token has purpose {signed.claims.get('purpose')!r}, not {MCP_PURPOSE!r}")


def _agent_policy(signed: SignedClaims) -> VerifiedAgentToken:
    """The agent lane's policy on a trusted cloud's token whose signature and claims checked."""
    claims = signed.claims
    _check_purpose(signed)
    if claims.get("kind") != AGENT_KIND:
        raise AssertionInvalidException(f"token 'kind' claim is {claims.get('kind')!r}, expected agent")
    # A cloud's purpose token may carry no role: it then holds the least, viewer.
    role_claim = claims.get("role", Role.VIEWER.value)
    role = next((r for r in AGENT_ROLES if r.value == role_claim), None)
    if role is None:
        raise AssertionInvalidException(f"token 'role' claim is {role_claim!r}, expected viewer or operator")
    label = claims.get("label")
    return VerifiedAgentToken(
        subject=signed.subject,
        role=role,
        jti=signed.jti,
        kid=signed.kid,
        issuer=signed.issuer,
        expires_at=signed.expires_at,
        auth_source=AUTH_SOURCE_CLOUD_AGENT,
        label=label if isinstance(label, str) else None,
        act=_act(claims),
    )
