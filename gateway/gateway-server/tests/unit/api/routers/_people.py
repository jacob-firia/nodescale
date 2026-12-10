# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A gateway app with the people routes, its users, and one signed-in browser per person.

Shared by the users, welcome and password-change route tests. Each browser is a
``TestClient`` of its own, so each holds its own session cookie. A test sets
the address a request comes from with the ``x-test-peer`` header, which only
this app reads (it stands for the client address uvicorn would put in scope).
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.middleware.auth import AuthMiddleware
from src.api.routers.auth_routes import router as auth_router
from src.api.routers.me_routes import router as me_router
from src.api.routers.setup_routes import router as setup_router
from src.api.routers.users_routes import router as users_router
from src.api.routers.welcome_routes import router as welcome_router
from src.infrastructure.auth.auth_rules import pwd_context
from src.infrastructure.auth.pending_codes_store import pending_codes_path
from src.infrastructure.auth.session_store import SessionStore
from src.infrastructure.auth.users_file_auth import users_file_auth
from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers

if TYPE_CHECKING:
    from pathlib import Path

    import httpx
    from starlette.types import ASGIApp, Receive, Scope, Send

PASSWORDS = {
    "alex.morgan": "alex-password-1",
    "jamie.chen": "jamie-password-1",
    "riley.park": "riley-password-1",
}
# An agent key record as the users file stores it; here only to show that nothing but its own routes touch it.
KEY = {
    "jti": "k1",
    "kid": "gw-1",
    "created_at": "2026-11-01T00:00:00+00:00",
    "expires_at": "2027-11-01T00:00:00+00:00",
    "cap": "operator",
    "last_used": "2026-11-19T09:00:00+00:00",
}


def write_people(users_file: Path, *, owners: tuple[str, ...] = ("alex.morgan",)) -> None:
    """Alex Morgan (owner), Jamie Chen (operator, with an agent key), Riley Park (viewer), plus *owners*."""
    hashes = {name: pwd_context.hash(password) for name, password in PASSWORDS.items()}
    users: dict[str, Any] = {
        "alex.morgan": {"hash": hashes["alex.morgan"], "role": "owner", "display_name": "Alex Morgan"},
        "jamie.chen": {
            "hash": hashes["jamie.chen"],
            "role": "operator",
            "display_name": "Jamie Chen",
            "agent_keys": [KEY],
        },
        "riley.park": {"hash": hashes["riley.park"], "role": "viewer", "display_name": "Riley Park"},
    }
    for name in owners:
        users.setdefault(name, {"hash": hashes.get(name, ""), "display_name": name})["role"] = "owner"
    users_file.write_text(json.dumps(users))


class _Peer:
    """Sets the request's client address from ``x-test-peer``, as uvicorn sets it from the socket."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            for name, value in scope.get("headers", []):
                if name == b"x-test-peer":
                    scope = {**scope, "client": (value.decode(), 50000)}
        await self.app(scope, receive, send)


def people_app(users_file: Path) -> FastAPI:
    gateway = FastAPI()
    register_domain_exception_handlers(gateway)
    gateway.add_middleware(AuthMiddleware)
    gateway.add_middleware(_Peer)
    gateway.state.session_store = SessionStore()
    gateway.state.auth_manager = users_file_auth(users_file)
    for router in (auth_router, setup_router, users_router, me_router, welcome_router):
        gateway.include_router(router)
    return gateway


def browser(gateway: FastAPI, username: str | None = None, password: str | None = None) -> TestClient:
    """A browser of its own, signed in as *username* when one is given."""
    client = TestClient(gateway)
    if username is not None:
        resp = client.post(
            "/api/v1/auth/login", json={"username": username, "password": password or PASSWORDS[username]}
        )
        assert resp.status_code == 200, resp.text
    return client


def users_on_disk(users_file: Path) -> dict[str, Any]:
    return json.loads(users_file.read_text())  # type: ignore[no-any-return]


def codes_on_disk(users_file: Path) -> dict[str, Any]:
    path = pending_codes_path(users_file)
    return json.loads(path.read_text()) if path.exists() else {}  # type: ignore[no-any-return]


def person(client: TestClient, username: str) -> dict[str, Any]:
    """*username*'s row as the owner's list shows it now."""
    rows = client.get("/api/v1/users").json()["data"]["users"]
    return next(row for row in rows if row["username"] == username)


def problem(resp: httpx.Response) -> tuple[int, str, str]:
    body = resp.json()
    return resp.status_code, body.get("title", ""), body.get("detail", "")


def welcome(
    client: TestClient, code: str, password: str, peer: str = "10.0.0.5", confirm: str | None = None
) -> httpx.Response:
    return client.post(
        "/api/v1/auth/welcome",
        json={"code": code, "password": password, "confirm": password if confirm is None else confirm},
        headers={"x-test-peer": peer},
    )
