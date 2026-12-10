# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration tests for exception handlers recording to ErrorStore.

Uses a minimal FastAPI app with all 4 exception handlers registered,
verifying that each handler records the error in the centralized store.

Uses httpx.AsyncClient with ASGITransport because the project's
starlette/httpx versions are incompatible (TestClient is broken).
"""

from collections.abc import AsyncGenerator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field

from src.infrastructure.errors import (
    ApiError,
    api_error_handler,
    http_exception_handler,
    init_error_store,
    unhandled_error_handler,
    validation_error_handler,
)

pytestmark = pytest.mark.integration


def _make_app() -> Any:
    """Create a minimal FastAPI app with all error handlers and a fresh ErrorStore."""
    store = init_error_store(capacity=100)

    app = FastAPI()

    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(404, http_exception_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)

    class ItemBody(BaseModel):
        name: str
        count: int = Field(ge=0)

    @app.get("/api/v1/nodes/missing")
    async def raise_api_error() -> None:
        raise ApiError(
            status=404,
            title="Node Not Found",
            detail="No node with that ID",
            type_uri="urn:problem-type:node-not-found",
        )

    @app.get("/api/v1/firmware/crash")
    async def raise_unhandled() -> None:
        msg = "unexpected kaboom"
        raise RuntimeError(msg)

    @app.post("/api/v1/nodes/validate")
    async def validate_body(body: ItemBody) -> Any:
        return {"ok": True}

    return app, store


@pytest.fixture
async def client_and_store() -> AsyncGenerator[Any, None]:
    """Create httpx async client with error handlers and a fresh ErrorStore."""
    app, store = _make_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c, store


class TestApiErrorRecording:
    """ApiError handler records to ErrorStore."""

    @pytest.mark.asyncio
    async def test_api_error_recorded(self, client_and_store: Any) -> None:
        client, store = client_and_store

        resp = await client.get("/api/v1/nodes/missing")

        assert resp.status_code == 404
        assert resp.headers["content-type"] == "application/problem+json"

        recent = store.get_recent()
        assert len(recent) == 1
        assert recent[0]["error_code"] == "urn:problem-type:node-not-found"
        assert recent[0]["component"] == "nodes"
        assert recent[0]["severity"] == "LOW"

    @pytest.mark.asyncio
    async def test_api_error_problem_detail_shape(self, client_and_store: Any) -> None:
        client, _store = client_and_store

        body = (await client.get("/api/v1/nodes/missing")).json()

        assert body["type"] == "urn:problem-type:node-not-found"
        assert body["title"] == "Node Not Found"
        assert body["status"] == 404
        assert "request_id" in body


class TestUnhandledErrorRecording:
    """Catch-all handler records unhandled exceptions as CRITICAL.

    Starlette's ServerErrorMiddleware always re-raises exceptions after
    sending the error response. httpx.ASGITransport propagates this, so
    we must use pytest.raises and verify the store side-effect instead of
    inspecting the HTTP response.
    """

    @pytest.mark.asyncio
    async def test_runtime_error_recorded_as_critical(self, client_and_store: Any) -> None:
        client, store = client_and_store

        with pytest.raises(RuntimeError, match="unexpected kaboom"):
            await client.get("/api/v1/firmware/crash")

        recent = store.get_recent()
        assert len(recent) == 1
        assert recent[0]["error_code"] == "RuntimeError"
        assert recent[0]["severity"] == "CRITICAL"
        assert recent[0]["component"] == "firmware"
        assert "unexpected kaboom" in recent[0]["message"]


class TestValidationErrorRecording:
    """Validation error handler records as LOW severity."""

    @pytest.mark.asyncio
    async def test_validation_error_recorded(self, client_and_store: Any) -> None:
        client, store = client_and_store

        resp = await client.post(
            "/api/v1/nodes/validate",
            json={"name": "test", "count": -1},
        )

        assert resp.status_code == 422

        recent = store.get_recent()
        assert len(recent) == 1
        assert recent[0]["error_code"] == "validation_error"
        assert recent[0]["severity"] == "LOW"

    @pytest.mark.asyncio
    async def test_validation_error_includes_details(self, client_and_store: Any) -> None:
        client, _store = client_and_store

        body = (
            await client.post(
                "/api/v1/nodes/validate",
                json={"name": "test", "count": -1},
            )
        ).json()

        assert body["type"] == "urn:problem-type:validation-error"
        assert body["errors"] is not None
        assert len(body["errors"]) > 0


class TestMultipleErrorsAccumulate:
    """Multiple errors accumulate in the store across requests."""

    @pytest.mark.asyncio
    async def test_three_different_errors(self, client_and_store: Any) -> None:
        client, store = client_and_store

        await client.get("/api/v1/nodes/missing")
        with pytest.raises(RuntimeError):
            await client.get("/api/v1/firmware/crash")
        await client.post("/api/v1/nodes/validate", json={"count": -1})

        recent = store.get_recent()
        assert len(recent) == 3
        # Newest first
        assert recent[0]["error_code"] == "validation_error"
        assert recent[1]["error_code"] == "RuntimeError"
        assert recent[2]["error_code"] == "urn:problem-type:node-not-found"
