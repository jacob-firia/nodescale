# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Authentication API endpoints."""

import logging
from datetime import UTC, datetime
from typing import Any, Literal, cast

from fastapi import APIRouter, Depends, Request, Response, status

from src.api.authz import Role, allowed_operations, require_role, role_of
from src.api.dependencies import (
    gateway_label,
    get_agent_token_registry,
    get_agent_trust_keys,
    get_assertion_replay_store,
    get_auth_manager,
    get_gateway_serial_id,
    get_key_store,
    get_session_store,
    get_trust_keyset,
)
from src.api.peer import peer_host
from src.api.schemas import LoginRequest
from src.api.schemas.auth import (
    AssertionRedeemResponse,
    CurrentUserResponse,
    LoginResponse,
    LogoutResponse,
)
from src.api.schemas.auth.agent_token_schemas import AgentSessionResponse
from src.api.schemas.auth_requests import AssertionRedeemRequest
from src.core.auth.agent_keys import AUTH_SOURCE_AGENT_KEY, AgentKeyRefused, key_expiry, session_expiry
from src.core.auth.agent_tokens import AGENT_KEY_PURPOSE, VerifiedAgentKey, verify_agent_credential
from src.core.auth.assertion_verifier import AGENT_KEY_KIND, verify_assertion
from src.core.auth.exceptions.auth_exceptions import (
    AssertionExpiredException,
    AssertionInvalidException,
    AssertionReplayedException,
    ForbiddenException,
)
from src.core.auth.ports import AgentTokenRegistryPort, AssertionReplayPort
from src.core.auth.use_cases.auth_service import AuthManager
from src.core.shared.clock import get_clock
from src.core.shared.schemas.camel_model import CamelModel
from src.infrastructure.auth.session_store import SessionStore
from src.infrastructure.config import Settings, get_settings
from src.infrastructure.response.envelope import ApiResponse, envelope

AgentRole = Literal["viewer", "operator"]
AgentSource = Literal["agent", "cloud-assert-agent", "agent-key"]

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


class RoleCheckResponse(CamelModel):
    """A passed role check: the role held and the role asked about."""

    role: Literal["owner", "operator", "viewer"]
    required_role: Literal["owner", "operator", "viewer"]


@router.post("/login", response_model=ApiResponse[LoginResponse], status_code=status.HTTP_200_OK)
async def login(
    data: LoginRequest,
    request: Request,
    response: Response,
    auth_mgr: AuthManager = Depends(get_auth_manager),
    sessions: SessionStore = Depends(get_session_store),
) -> ApiResponse[LoginResponse]:
    """Sign in with a username and password.

    Five wrong passwords in a minute from one address, and that address is
    refused (429, with Retry-After) even the right password until the minute
    has passed; other addresses sign in meanwhile.
    """
    user = await auth_mgr.sign_in(data.username, data.password, peer_host(request) or "unknown")
    session_id = sessions.create_session(user)

    _set_session_cookie(request, response, session_id)

    return envelope(LoginResponse(message="Login successful", user=user))


def _set_session_cookie(request: Request, response: Response, session_id: str) -> None:
    """Attach the session cookie.

    Shared by every path that mints a session so the flags cannot drift between
    them: a redeemed assertion is exactly as protected as a password login.

    The cookie is ``Secure`` when the browser reached the gateway over HTTPS, so
    it is never sent back in clear, and not over HTTP, where a ``Secure`` cookie
    would never come back at all. The request's scheme says which: its own, or
    the ``X-Forwarded-Proto`` of a proxy uvicorn trusts (``forwarded_allow_ips``,
    the loopback; ``src/cli/serve/run.py``). uvicorn ignores the header from any
    other address, so a client cannot claim HTTPS for itself.
    """
    response.set_cookie(
        key="session",
        value=session_id,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
    )


@router.post(
    "/logout",
    response_model=ApiResponse[LogoutResponse],
    status_code=status.HTTP_200_OK,
)
async def logout(
    request: Request,
    response: Response,
    sessions: SessionStore = Depends(get_session_store),
) -> ApiResponse[LogoutResponse]:
    """Logout endpoint."""
    session_id = request.cookies.get("session")
    if session_id:
        sessions.delete_session(session_id)
    response.delete_cookie(key="session")
    return envelope(LogoutResponse(message="Logged out successfully"))


@router.get(
    "/me",
    response_model=ApiResponse[CurrentUserResponse],
    status_code=status.HTTP_200_OK,
)
async def get_me(
    request: Request,
    user: dict[str, Any] = Depends(require_role(Role.VIEWER)),
) -> ApiResponse[CurrentUserResponse]:
    """The signed-in user, with the role every route is checked against and what that role may call."""
    role = role_of(user)
    return envelope(
        CurrentUserResponse(
            username=user["username"],
            is_admin=role is Role.OWNER,
            display_name=user.get("display_name", user["username"]),
            role=role,
            can=allowed_operations(request.app.routes, role),
        )
    )


@router.get(
    "/check/{role}",
    response_model=ApiResponse[RoleCheckResponse],
    status_code=status.HTTP_200_OK,
    responses={403: {"description": "Signed in, but below the named role"}},
)
async def check_role(
    role: Role,
    user: dict[str, Any] = Depends(require_role(Role.VIEWER)),
) -> ApiResponse[RoleCheckResponse]:
    """200 when the signed-in user holds *role* or higher, 403 when not.

    A yes/no for a gate that cannot read a payload: a reverse proxy's
    ``forward_auth`` sends the request's cookies to, say,
    ``/api/v1/auth/check/owner`` and passes the page on only on a 2xx. The 403
    is the role problem body (``role``, ``required_role``), which the proxy
    copies back to the client. Any signed-in user may ask (declared
    ``viewer``); 401 when nobody is signed in; 422 for a role that does not
    exist.
    """
    held = role_of(user)
    if not held.at_least(role):
        raise ForbiddenException(role=held.value, required_role=role.value)
    return envelope(RoleCheckResponse(role=held.value, required_role=role.value))


@router.post(
    "/assert",
    response_model=ApiResponse[AssertionRedeemResponse],
    status_code=status.HTTP_200_OK,
)
async def redeem_assertion(
    data: AssertionRedeemRequest,
    request: Request,
    response: Response,
    sessions: SessionStore = Depends(get_session_store),
    settings: Settings = Depends(get_settings),
    trust_keys: dict[str, Any] = Depends(get_trust_keyset),
    replay: AssertionReplayPort = Depends(get_assertion_replay_store),
    serial: str = Depends(get_gateway_serial_id),
) -> ApiResponse[AssertionRedeemResponse]:
    """Exchange a cloud-signed assertion for a normal gateway session.

    The offline half of gateway access. The cloud signed a statement naming a
    developer and this gateway; verification is pure local math against a public
    key already in the image, so this works with the cloud unreachable — which is
    usually why someone is here over SSH in the first place.

    Public (no session required) by necessity: it is how a session is obtained.
    What guards it is the signature, the audience binding to this gateway's
    serial, a one-hour expiry, and single use.

    Raises:
        AssertionInvalidException: Bad signature, wrong gateway, malformed token.
        AssertionExpiredException: Outside the validity window — usually clock drift.
        AssertionReplayedException: This assertion was already redeemed.
    """
    if not settings.AUTH_ASSERTION_ENABLED:
        raise AssertionInvalidException("cloud-signed assertions are disabled on this gateway")

    leeway = settings.AUTH_ASSERTION_LEEWAY_SECONDS

    # Raises on any failure; the two exception types are kept distinct so an
    # operator sees "your clock is wrong" rather than a generic auth error.
    verified = verify_assertion(
        data.assertion,
        trust_keys,
        serial,
        leeway_seconds=leeway,
    )

    # Only after the signature checks out. The insert IS the single-use check —
    # a concurrent double-redeem loses on the primary key, not on timing.
    expires_at = datetime.fromtimestamp(verified.expires_at, UTC).replace(tzinfo=None)
    if not replay.claim(verified.jti, expires_at, leeway_seconds=leeway):
        log.warning("Rejected replayed assertion jti=%s subject=%s", verified.jti, verified.subject)
        raise AssertionReplayedException
    replay.evict_expired()

    user: dict[str, Any] = {
        "username": verified.subject,
        # Honour what the cloud signed. The gateway never decides the role itself.
        "role": verified.role.value,
        "is_admin": verified.role is Role.OWNER,
        # human or agent, so the audit trail and the console can tell them apart.
        "kind": verified.kind,
        "display_name": verified.subject,
        # Marks how this session was obtained, so an action found in the audit
        # trail later is attributable to the assertion lane rather than to a
        # password login that never happened.
        "auth_source": "cloud-assert",
        "assertion_jti": verified.jti,
        "assertion_kid": verified.kid,
    }
    if verified.sid is not None:
        # Traceability only — never consulted for any authorization decision.
        user["agent_session_id"] = verified.sid

    session_id = sessions.create_session(user)
    _set_session_cookie(request, response, session_id)

    session = sessions.get_session(session_id)
    session_expires = session["expires_at"].isoformat() if session else ""

    log.info(
        "Minted session from cloud assertion: subject=%s kind=%s role=%s kid=%s jti=%s sid=%s",
        verified.subject,
        verified.kind,
        verified.role.value,
        verified.kid,
        verified.jti,
        verified.sid,
    )

    return envelope(
        AssertionRedeemResponse(
            message="Session established from cloud assertion",
            user=user,
            session_id=session_id,
            expires_at=session_expires,
        )
    )


@router.post(
    "/agent-session",
    response_model=ApiResponse[AgentSessionResponse],
    status_code=status.HTTP_200_OK,
)
async def agent_session(
    request: Request,
    response: Response,
    sessions: SessionStore = Depends(get_session_store),
    settings: Settings = Depends(get_settings),
    trust_keys: dict[str, Any] = Depends(get_agent_trust_keys),
    registry: AgentTokenRegistryPort = Depends(get_agent_token_registry),
    serial: str = Depends(get_gateway_serial_id),
    store: Any = Depends(get_key_store),
    auth_mgr: AuthManager = Depends(get_auth_manager),
) -> ApiResponse[AgentSessionResponse]:
    """Exchange a person's agent key, or a trusted cloud's agent token (``Authorization: Bearer``), for its one session.

    An agent's host presents its token on every request and calls the gateway
    with the session this returns, never with the token. The same live token
    gives the same session, so using it again is not a replay; the session ends
    when the token does, or the moment the token or its key is revoked.

    Public (no session required) because it is how an agent gets one. What
    guards a cloud's token is the token: a trusted cloud's signature, this
    gateway's serial as audience, the ``mcp`` purpose, a viewer or operator
    role, an unexpired lifetime and no revocation. An agent token this gateway
    minted before agent keys replaced them is refused, with words that say to
    make a key.

    A person's agent key is exchanged here too: signed only by the gateway's
    own agent key, it carries no role, and the account decides. It works while
    the account holds it, unexpired and used within 90 days, and acts at the
    lowest of the person's role now, the key's cap and operator. Its session
    lasts a day at most; using the key again within it gives the same session,
    with the role read again. Every request on that session reads the account
    again too (the auth middleware), so a key never acts above the person's
    role now, its cap or operator, and a removal, rotate or turn-off stops it
    at the agent's next request.

    Raises:
        AssertionInvalidException: No token, a bad or revoked one, or one not for the agent lane.
        AssertionExpiredException: Outside the validity window.
    """
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AssertionInvalidException("an agent session needs an agent token as Authorization: Bearer")
    clock = get_clock()
    own = store.existing_key(AGENT_KEY_PURPOSE)
    try:
        verified_any = verify_agent_credential(
            token.strip(),
            trust_keys,
            serial,
            own_kid=own.kid if own is not None else None,
            now=clock.now,
            leeway_seconds=settings.AUTH_ASSERTION_LEEWAY_SECONDS,
        )
    except AgentKeyRefused as refused:
        log.warning("Refused an agent token this gateway minted before agent keys (reason=%s)", refused.reason)
        raise AssertionInvalidException(
            auth_mgr.agent_keys.refusal(refused.reason, gateway_label(request.app))
        ) from None
    except AssertionExpiredException as expired:
        if expired.kind == AGENT_KEY_KIND:
            raise AssertionExpiredException(
                auth_mgr.agent_keys.refusal("expired", gateway_label(request.app))
            ) from None
        raise
    if isinstance(verified_any, VerifiedAgentKey):
        return await _agent_key_session(request, response, verified_any, sessions, auth_mgr)
    verified = verified_any
    if registry.is_revoked(verified.jti, verified.kid):
        log.warning("Refused a revoked agent token jti=%s kid=%s", verified.jti, verified.kid)
        raise AssertionInvalidException("this agent token has been revoked")

    session_id = sessions.find_session(lambda user: user.get("agent_token_jti") == verified.jti)
    expires_at = datetime.fromtimestamp(verified.expires_at, UTC)
    if session_id is None:
        user: dict[str, Any] = {
            "username": verified.subject,
            "role": verified.role.value,
            "is_admin": False,
            "kind": "agent",
            "display_name": verified.label or verified.subject,
            # Every audit line names the agent lane: cloud-assert-agent, the
            # only source a token (rather than a person's key) has.
            "auth_source": verified.auth_source,
            # The actor every audit line names: "<subject> via <cloud>" when a
            # cloud acts for the subject and says so in the token's act claim.
            "actor": verified.actor,
            "agent_token_jti": verified.jti,
            "assertion_kid": verified.kid,
        }
        session_id = sessions.create_session(user, expires_at=expires_at)
        log.info(
            "Opened an agent session: subject=%s act=%s role=%s source=%s kid=%s jti=%s",
            verified.subject,
            verified.act or "-",
            verified.role.value,
            verified.auth_source,
            verified.kid,
            verified.jti,
        )
    _set_session_cookie(request, response, session_id)
    return envelope(
        AgentSessionResponse(
            session_id=session_id,
            # The token policy refuses owner and names one of the agent sources; the response
            # model checks both again, so a slip answers 500 rather than an owner's session.
            role=cast("AgentRole", verified.role.value),
            auth_source=cast("AgentSource", verified.auth_source),
            expires_at=expires_at,
        )
    )


async def _agent_key_session(
    request: Request,
    response: Response,
    verified: VerifiedAgentKey,
    sessions: SessionStore,
    auth_mgr: AuthManager,
) -> ApiResponse[AgentSessionResponse]:
    """The session a person's agent key opens, decided by the account as it is now."""
    keys = auth_mgr.agent_keys
    try:
        checked = keys.check(verified.username, verified.jti, verified.kid)
    except AgentKeyRefused as refused:
        log.warning("Refused an agent key: user=%s jti=%s reason=%s", verified.username, verified.jti, refused.reason)
        raise AssertionInvalidException(keys.refusal(refused.reason, gateway_label(request.app))) from None
    await keys.touch(verified.username, verified.jti)
    role = checked.acting
    session_id = sessions.find_session(lambda user: user.get("agent_key_jti") == verified.jti)
    expires_at: datetime | None = None
    held = sessions.get_session(session_id) if session_id is not None else None
    if held is None:
        session_id = None
    else:
        expires_at = held["expires_at"]
        if held["user"].get("role") != role.value:
            held["user"] = {**held["user"], "role": role.value}
    if session_id is None:
        expires_at = session_expiry(key_expiry(checked.key), get_clock().now())
        user: dict[str, Any] = {
            "username": verified.username,
            "role": role.value,
            "is_admin": False,
            "kind": "agent",
            "display_name": f"{checked.record.get('display_name') or verified.username} via agent",
            "auth_source": AUTH_SOURCE_AGENT_KEY,
            "actor": f"{verified.username} via agent",
            "agent_key_jti": verified.jti,
            "assertion_kid": verified.kid,
        }
        session_id = sessions.create_session(user, expires_at=expires_at)
        log.info(
            "Opened an agent key session: user=%s role=%s kid=%s jti=%s",
            verified.username,
            role.value,
            verified.kid,
            verified.jti,
        )
    assert session_id is not None
    assert expires_at is not None
    _set_session_cookie(request, response, session_id)
    # A key acts at operator at most (``acting_role``), so its session is never an owner's.
    return envelope(
        AgentSessionResponse(
            session_id=session_id, role=cast("AgentRole", role.value), auth_source="agent-key", expires_at=expires_at
        )
    )
