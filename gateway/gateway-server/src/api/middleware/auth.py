# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Authentication middleware."""

import logging
from typing import Any

from fastapi import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from src.api.dependencies.site_label import gateway_label
from src.api.peer import is_trusted_cloud_origin, peer_host
from src.core.auth.agent_keys import AUTH_SOURCE_AGENT_KEY, AgentKeyRefused
from src.core.auth.constants import is_public_path
from src.core.auth.roles import Role, role_of
from src.core.auth.user_changes import UsersUnreadableError
from src.infrastructure.config import get_settings
from src.infrastructure.server.request_context import actor_var, auth_source_var

log = logging.getLogger(__name__)

#: The header a cloud's tunnel doors send next to ``X-Cloud-User``: the
#: role the cloud computed for that user.
CLOUD_ROLE_HEADER = "X-Cloud-Role"


def check_cloud_auth(request: Request) -> dict[str, Any] | None:
    """Authenticate a request pre-authorized by the cloud portal.

    The cloud backend proxies tunnelled requests to the gateway's Caddy
    (``http://<gateway-address>:8000``), which forwards to this server on
    ``127.0.0.1:8080``, injecting ``X-Cloud-User`` with the authenticated
    operator's email. The browser cannot influence that header: the cloud
    proxy builds a fresh header set per request rather than forwarding the
    incoming one.

    But *any* host that can reach the gateway can send the same header:
    Caddy's ``:8000`` is reachable, and so is this server's ``:8080`` wherever
    ``API_HOST`` puts it beyond the loopback. Without a guard, such a host
    could send ``X-Cloud-User: anything`` and obtain a session with no
    password. So the header is honored only when the request's **origin** is
    allowlisted in ``API_CLOUD_TRUSTED_ORIGINS`` (the one known address the
    cloud reaches the gateway from). An untrusted origin falls through to session auth exactly as if the
    header were absent.

    The origin used is ``request.client.host``, which is the true remote
    address on both the Caddy path and the direct ``:8080`` path, and is not
    forgeable from headers — see ``src/api/peer.py``. Note that a loopback
    check would be the *wrong* test here: the cloud is a remote peer and never
    presents as loopback.

    The cloud also says what the user may do: ``X-Cloud-Role`` carries the
    site role it computed, and is honoured only with ``X-Cloud-User`` and
    behind the same origin guard. Without it, the gateway decides: viewer once
    ``API_CLOUD_ROLE_REQUIRED`` is set, otherwise the role
    ``API_CLOUD_USER_ROLE`` names (viewer unless the gateway is set otherwise).
    See ``cloud_role`` for how the values become a role. This grant and the
    origin guard above must ship together: the grant alone would widen the
    spoof rather than close it. The user dict carries ``role`` and
    ``is_admin`` (``role == "owner"``) so the remaining ``require_admin``
    callers keep working.

    Args:
        request: Incoming request

    Returns:
        User dict if cloud-authenticated, None otherwise
    """
    cloud_user = request.headers.get("X-Cloud-User")
    if not cloud_user:
        return None

    # Explicit `if` rather than `assert` — the container runs `python -O`,
    # which strips assertions and would make this guard fail open.
    settings = get_settings()
    if not is_trusted_cloud_origin(request, settings.get_cloud_trusted_origins()):
        log.warning(
            "Ignoring X-Cloud-User from untrusted origin %s — not in API_CLOUD_TRUSTED_ORIGINS.",
            peer_host(request) or "unknown",
        )
        return None

    role = cloud_role(
        request.headers.get(CLOUD_ROLE_HEADER),
        role_required=settings.API_CLOUD_ROLE_REQUIRED is True,
        absent=settings.cloud_user_role(),
    )
    return {
        "username": cloud_user,
        "role": role.value,
        "is_admin": role is Role.OWNER,
        "auth_source": "cloud",
    }


def cloud_role(header: str | None, *, role_required: bool, absent: Role = Role.OWNER) -> Role:
    """The role a trusted cloud request's ``X-Cloud-Role`` value gives.

    - ``owner``, ``operator`` or ``viewer``: that role.
    - any other value: ``viewer`` (fail closed; a typo never grants).
    - absent: *absent* (the gateway's ``API_CLOUD_USER_ROLE``) while
      ``API_CLOUD_ROLE_REQUIRED`` is false, so a cloud that predates roles
      keeps what the gateway grants it; ``viewer`` once it is true.

    Matched exactly: the contract spells roles in lowercase everywhere, and a
    cloud that sends anything else is broken, not to be second-guessed.
    """
    if header is None:
        return Role.VIEWER if role_required else absent
    try:
        return Role(header)
    except ValueError:
        return Role.VIEWER


class AuthMiddleware:
    """Middleware to enforce authentication on protected endpoints.

    The SessionStore singleton is resolved lazily from ``request.app.state``
    on every request so that the middleware can be registered before the
    lifespan initializes the store (lifespan runs after middleware is wired).

    Pure ASGI rather than ``BaseHTTPMiddleware``, whose per-request task and
    response wrapping cost several milliseconds on a gateway's Pi. The user
    goes into ``scope["state"]``, which is where every downstream
    ``request.state`` reads it from; a refusal is sent as a plain response
    without calling the rest of the stack.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._auth_bypass_warned = False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        outcome = self._authenticate(request)
        if isinstance(outcome, Response):
            await outcome(scope, receive, send)
            return
        if outcome is None:
            await self.app(scope, receive, send)
            return

        # The user and the attribution it carries, for the life of the
        # request and no longer.
        user, actor, auth_source = outcome
        request.state.user = user
        actor_token = actor_var.set(actor)
        auth_source_token = auth_source_var.set(auth_source)
        try:
            await self.app(scope, receive, send)
        finally:
            auth_source_var.reset(auth_source_token)
            actor_var.reset(actor_token)

    def _authenticate(self, request: Request) -> Response | tuple[dict[str, Any], str, str] | None:
        """Decide one request: a refusal, an authenticated user, or ``None`` to pass it through unauthenticated.

        The user comes with the actor and auth source to record for it.
        """
        settings = get_settings()

        # Skip auth if disabled (DEV_DISABLE_AUTH in .env)
        if settings.DEV_DISABLE_AUTH:
            if not self._auth_bypass_warned:
                log.warning(
                    "DEV_DISABLE_AUTH is enabled — all requests bypass auth as an owner. " "DO NOT use in production."
                )
                self._auth_bypass_warned = True
            return (
                {"username": "dev", "role": Role.OWNER.value, "is_admin": True, "display_name": "dev"},
                "dev",
                "dev",
            )

        # Skip auth for public paths
        if is_public_path(request.url.path) or request.method == "OPTIONS":
            return None

        # Skip auth for non-API paths
        if not request.url.path.startswith("/api"):
            return None

        # Check cloud auth first (requests from cloud portal)
        cloud_user = check_cloud_auth(request)
        if cloud_user:
            return cloud_user, cloud_user["username"], cloud_user.get("auth_source", "cloud")

        # Fall back to local session auth
        session_id = request.cookies.get("session")
        if not session_id:
            return JSONResponse(status_code=401, content={"detail": "Not authenticated"})

        session_store = getattr(request.app.state, "session_store", None)
        if session_store is None:
            return JSONResponse(status_code=503, content={"detail": "Service starting up"})

        session_data = session_store.get_session(session_id)
        if not session_data:
            return JSONResponse(status_code=401, content={"detail": "Invalid or expired session"})

        user = self._current_user(request, session_store, session_id, session_data)
        if isinstance(user, Response):
            return user
        # An agent session names its actor apart: the subject, and the cloud acting for it.
        return user, user.get("actor") or user.get("username", "unknown"), user.get("auth_source", "session")

    @classmethod
    def _current_user(
        cls, request: Request, session_store: Any, session_id: str, session_data: dict[str, Any]
    ) -> dict[str, Any] | Response:
        """The session's user as the users file has them now, or the answer that refuses the request.

        A password session and an agent key session are read again on every
        request; any other session (a cloud's, an agent token's) stands as made.
        """
        user: dict[str, Any] = session_data["user"]
        if user.get("auth_source") == AUTH_SOURCE_AGENT_KEY:
            return cls._agent_key_user(request, session_store, session_id, session_data)
        if user.get("auth_source") != "session":
            return user
        try:
            current = cls._current_password_user(request, session_store, session_id, session_data)
        except UsersUnreadableError as exc:
            # No good copy of the users is held: refuse without signing the user out, and name
            # no host path. The request passes again once the file is fixed.
            log.error("Refused a request: %s", exc)  # noqa: TRY400 — the reason, not a traceback, is the news
            return JSONResponse(status_code=503, content={"detail": "The gateway's users file cannot be read"})
        if current is None:
            return JSONResponse(status_code=401, content={"detail": "This user no longer exists"})
        return current

    @staticmethod
    def _agent_key_user(
        request: Request, session_store: Any, session_id: str, session_data: dict[str, Any]
    ) -> dict[str, Any] | Response:
        """An agent key session's user, acting at the role the account and the key give it now; else the refusal.

        Read on every request, like a password session: a demotion counts from the
        agent's next request; a removal, a rotate, a turn-off, an expiry or 90 idle
        days refuse it there, and its session ends.
        """
        user: dict[str, Any] = session_data["user"]
        auth_manager = getattr(request.app.state, "auth_manager", None)
        if auth_manager is None:
            # No users to check the key against: refuse rather than trust the session's copy.
            return JSONResponse(status_code=503, content={"detail": "Service starting up"})
        try:
            checked = auth_manager.agent_keys.check(
                user.get("username", ""), user.get("agent_key_jti", ""), user.get("assertion_kid")
            )
        except UsersUnreadableError as exc:
            log.error("Refused a request: %s", exc)  # noqa: TRY400 — the reason, not a traceback, is the news
            return JSONResponse(status_code=503, content={"detail": "The gateway's users file cannot be read"})
        except AgentKeyRefused as refused:
            session_store.delete_session(session_id)
            log.info("Ended the agent key session of %s: %s", user.get("username"), refused.reason)
            detail = auth_manager.agent_keys.refusal(refused.reason, gateway_label(request.app))
            return JSONResponse(status_code=401, content={"detail": detail})
        if user.get("role") != checked.acting.value:
            user = {**user, "role": checked.acting.value}
            session_data["user"] = user
        return user

    @staticmethod
    def _current_password_user(
        request: Request, session_store: Any, session_id: str, session_data: dict[str, Any]
    ) -> dict[str, Any] | None:
        """A password session's user with the role the users file gives it now, or ``None`` when it is gone.

        Read on every request, so removing a user ends their sessions and a
        role change counts from the next request. The users file is read only
        when its stamp moved: one ``stat`` per request, whatever the fleet.
        A removed user's session is deleted.
        """
        user: dict[str, Any] = session_data["user"]
        auth_manager = getattr(request.app.state, "auth_manager", None)
        if auth_manager is None:
            return user
        record = auth_manager.current_record(user.get("username", ""))
        if record is None:
            session_store.delete_session(session_id)
            log.info("Ended the session of %s: the user no longer exists", user.get("username"))
            return None
        role = role_of(record)
        if user.get("role") != role.value:
            user = {**user, "role": role.value, "is_admin": role is Role.OWNER}
            session_data["user"] = user
        return user
