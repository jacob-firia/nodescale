# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Bare FastAPI apps for the role-check tests."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI

from src.api.authz.fallback import refuse_undeclared
from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from starlette.requests import Request
    from starlette.responses import Response


def bare_app(user: dict[str, Any] | None = None) -> FastAPI:
    """An app with deny-by-default and the domain handlers, signing *user* in on every request."""
    app = FastAPI(dependencies=[Depends(refuse_undeclared)])
    register_domain_exception_handlers(app)

    @app.middleware("http")
    async def sign_in(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        request.state.user = user
        return await call_next(request)

    return app


def user_with(role: str | None = None, **extra: Any) -> dict[str, Any]:
    """A signed-in user dict carrying *role* (omitted when ``None``)."""
    user: dict[str, Any] = {"username": "a@b.com", **extra}
    if role is not None:
        user["role"] = role
    return user
