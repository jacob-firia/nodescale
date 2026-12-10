# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Every route of the reference application declares a role, and every role below it is refused.

A product composed with packs runs its own copy of these checks, with its
tests, reusing ``_route_roles``.

- The coverage check runs over the live app's routes, hidden ones included:
  a route with no role fails it.
- The committed ``demo.route-roles.json`` must match the app; refresh it with
  ``UPDATE_SNAPSHOTS=1``.
- The refusal cases are generated from that file, one per route and role
  below its minimum, and each must answer 403 before its handler runs.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest
from fastapi.testclient import TestClient

from src.api.authz import X_MIN_ROLE, Role
from src.api.authz.fallback import UNDECLARED_DETAIL
from tests.snapshots._helpers import require_snapshot, should_update, snapshot_path, write_snapshot
from tests.snapshots._route_roles import (
    committed_rows,
    composed_app,
    concrete_path,
    coverage_problems,
    public_reason,
    refusal_cases,
    route_role_rows,
    route_roles_path,
    sign_in_headers,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from fastapi import FastAPI

PRODUCT = "demo"


def _build() -> FastAPI:
    from src.composition.demo import create_app

    return create_app()


ROWS = committed_rows(PRODUCT)
CASES = refusal_cases(ROWS)


@pytest.fixture(scope="module")
def started() -> Iterator[tuple[FastAPI, TestClient]]:
    """The demo app with login on and its lifespan running, shared by the module."""
    with composed_app(_build, DEV_DISABLE_AUTH="false") as app, TestClient(app) as client:
        yield app, client


def test_every_route_declares_a_role() -> None:
    with composed_app(_build) as app:
        rows = route_role_rows(app)
    assert rows, "the app has no /api routes"
    assert coverage_problems(rows) == []


def test_route_roles_file_matches_the_app() -> None:
    with composed_app(_build) as app:
        rows = route_role_rows(app)
    path = route_roles_path(PRODUCT)
    if should_update():
        write_snapshot(path, rows)
        pytest.skip(f"Route roles written to {path}")
    require_snapshot(path)
    assert rows == json.loads(path.read_text(encoding="utf-8")), (
        f"{path.name} is stale: a route or its role changed. Review the change and refresh it with "
        "UPDATE_SNAPSHOTS=1 uv run pytest tests/snapshots/test_route_roles.py"
    )


def test_the_refusal_cases_cover_the_file() -> None:
    """Guards the generation: an empty or truncated file would make every case vanish."""
    assert len(ROWS) > 150
    assert len(CASES) > 100
    assert {row["role"] for row in ROWS} == {"viewer", "operator", "owner", "public"}


@pytest.mark.parametrize(("method", "path", "role"), CASES, ids=[f"{r}-{m}-{p}" for m, p, r in CASES])
def test_a_role_below_the_minimum_is_refused(
    started: tuple[FastAPI, TestClient], method: str, path: str, role: str
) -> None:
    app, client = started
    response = client.request(method, concrete_path(path), headers=sign_in_headers(app, Role(role)))
    assert response.status_code == 403, f"{role} reached {method} {path}: {response.status_code} {response.text}"


def test_a_viewer_reaches_every_read(started: tuple[FastAPI, TestClient]) -> None:
    """Every viewer route answers a viewer with something other than 401 or 403."""
    app, client = started
    headers = sign_in_headers(app, Role.VIEWER)
    refused = [
        f"{row['method']} {row['path']}: {status}"
        for row in ROWS
        if row["role"] == "viewer"
        and (status := client.request(row["method"], concrete_path(row["path"]), headers=headers).status_code)
        in (401, 403)
    ]
    assert refused == []


def test_a_planted_route_with_no_role_is_refused_and_fails_coverage() -> None:
    with composed_app(_build, DEV_DISABLE_AUTH="false") as app:

        @app.post("/api/v1/planted")
        async def planted() -> str:
            return "should never run"

        @app.get("/api/v1/planted-hidden", include_in_schema=False)
        async def planted_hidden() -> str:
            return "should never run"

        problems = coverage_problems(route_role_rows(app))
        with TestClient(app) as client:
            owner = sign_in_headers(app, Role.OWNER)
            post = client.post("/api/v1/planted", headers=owner)
            get = client.get("/api/v1/planted-hidden", headers=owner)
    assert any("POST /api/v1/planted:" in line for line in problems)
    assert any("GET /api/v1/planted-hidden:" in line for line in problems)
    for response in (post, get):
        assert response.status_code == 403
        assert response.json()["detail"] == UNDECLARED_DETAIL


def test_every_schema_operation_carries_its_role() -> None:
    """The committed OpenAPI snapshot shows each operation's role to the console and agents."""
    path = snapshot_path(PRODUCT)
    require_snapshot(path)
    spec: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    missing = [
        f"{method.upper()} {route}"
        for route, operations in spec["paths"].items()
        for method, operation in operations.items()
        if route.startswith("/api") and public_reason(route) is None and X_MIN_ROLE not in operation
    ]
    assert missing == []
