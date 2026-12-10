# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The route-roles record: every API route of a composed app and the role it needs.

One generated file per product beside the OpenAPI snapshots
(``{product}.route-roles.json``) is the reviewed record of who may call what.
It is generated from the app's routes rather than from ``openapi.json``,
because the diagnostic lanes and a few others are ``include_in_schema=False``
and never appear in the schema. ``UPDATE_SNAPSHOTS=1`` rewrites it.

The coverage check, the refusal cases and the staleness check all read the
same rows, so the three cannot disagree about which routes exist.
"""

from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from fastapi.routing import APIRoute

from src.api.authz import Role
from src.api.authz.route_roles import route_min_role
from src.core.auth.constants import is_public_path
from src.infrastructure.config.settings import reset_settings
from src.infrastructure.database.session import reset_database
from src.simulation.mock.mesh_bus import InMemoryMeshBus, MockCoAPRPC, MockUDP6RPC
from tests.snapshots._helpers import ENV_OVERRIDES, SNAPSHOT_DIR

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from fastapi import FastAPI

#: Why each public path needs no role. Every public path must match one entry:
#: a public path nobody can explain is a finding, not a row.
PUBLIC_REASONS: tuple[tuple[str, str], ...] = (
    ("/api/health", "liveness and readiness probes; no data"),
    ("/api/v1/auth/", "signs a caller in or out, so it cannot need a session"),
    ("/api/v1/setup/", "claims a gateway with no owner yet, with the one-time code from its log"),
    ("/api/internal/", "same-host loopback lane, refused to any other address by require_loopback"),
)

#: Non-GET routes a viewer may call, each with its reason. Every other write
#: needs at least an operator.
NON_GET_VIEWER: dict[tuple[str, str], str] = {
    ("POST", "/api/v1/me/password"): "a viewer may change their own password",
    ("POST", "/api/v1/me/agent-key"): "a viewer may make their own agent key, capped at viewer",
    ("POST", "/api/v1/me/agent-key/rotate"): "a viewer may replace their own agent key",
    ("DELETE", "/api/v1/me/agent-key"): "a viewer may turn off their own agent key",
}

ROLES_BELOW: dict[str, tuple[Role, ...]] = {
    Role.VIEWER.value: (),
    Role.OPERATOR.value: (Role.VIEWER,),
    Role.OWNER.value: (Role.VIEWER, Role.OPERATOR),
}


def route_roles_path(product: str, folder: Path = SNAPSHOT_DIR) -> Path:
    """The committed route-roles file of *product* in *folder* (the framework's by default)."""
    return folder / f"{product}.route-roles.json"


def public_reason(path: str) -> str | None:
    """Why *path* needs no role, or ``None`` when it is not public."""
    if not is_public_path(path) and not _is_public_template(path):
        return None
    return next((reason for prefix, reason in PUBLIC_REASONS if path.startswith(prefix)), "UNEXPLAINED")


def _is_public_template(path: str) -> bool:
    # A public prefix route with a path parameter: test it as a concrete path.
    return "{" in path and is_public_path(concrete_path(path))


def route_role_rows(app: FastAPI) -> list[dict[str, Any]]:
    """One row per method and path of every ``/api`` route, sorted.

    ``role`` is the declared minimum role, ``public`` for a public path, or
    ``none`` for a route that declares nothing (which the coverage check fails).
    """
    rows: list[dict[str, Any]] = []
    for route in app.routes:
        if not isinstance(route, APIRoute) or not route.path.startswith("/api"):
            continue
        role = route_min_role(route)
        reason = public_reason(route.path)
        for method in sorted(route.methods or ()):
            row: dict[str, Any] = {
                "method": method,
                "path": route.path,
                "role": role.value if role else ("public" if reason else "none"),
                "in_schema": route.include_in_schema,
            }
            if role is None and reason:
                row["reason"] = reason
            rows.append(row)
    return sorted(rows, key=lambda row: (row["path"], row["method"]))


def coverage_problems(rows: list[dict[str, Any]]) -> list[str]:
    """Every row that breaks the rules, as one line each (empty when none do)."""
    problems: list[str] = []
    for row in rows:
        where = f"{row['method']} {row['path']}"
        if row["role"] == "none":
            problems.append(f"{where}: declares no role; add require_role (or min_role) to it")
        elif row.get("reason") == "UNEXPLAINED":
            problems.append(f"{where}: public, but no entry in PUBLIC_REASONS explains why")
        elif (
            row["role"] == Role.VIEWER.value
            and row["method"] != "GET"
            and (row["method"], row["path"]) not in NON_GET_VIEWER
        ):
            problems.append(f"{where}: a write a viewer may call; list it in NON_GET_VIEWER with a reason")
    return problems


def refusal_cases(rows: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """``(method, path, role)`` for each role below each route's minimum."""
    return [(row["method"], row["path"], below.value) for row in rows for below in ROLES_BELOW.get(row["role"], ())]


def concrete_path(template: str) -> str:
    """*template* with every path parameter filled with a placeholder value."""
    return re.sub(r"\{[^}]+\}", "x", template)


@contextmanager
def composed_app(build: Callable[[], FastAPI], **env: str) -> Iterator[FastAPI]:
    """A product's app, built under the snapshot environment plus *env*, with the mock mesh.

    The environment and the settings are restored afterwards. The app is not
    started; enter ``TestClient(app)`` inside the block to run its lifespan.
    """
    overrides = {**ENV_OVERRIDES, **env}
    original = {key: os.environ.get(key) for key in overrides}
    os.environ.update(overrides)
    reset_settings()
    reset_database()
    InMemoryMeshBus.reset()
    Path("uploads").mkdir(parents=True, exist_ok=True)
    try:
        with (
            patch("src.mesh.transport_factory._coap_override", MockCoAPRPC),
            patch("src.mesh.transport_factory._udp6_override", MockUDP6RPC),
        ):
            yield build()
    finally:
        for key, value in original.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        reset_settings()
        reset_database()


def committed_rows(product: str, folder: Path = SNAPSHOT_DIR) -> list[dict[str, Any]]:
    """The committed route-roles rows of *product* in *folder* (empty when the file is missing)."""
    path = route_roles_path(product, folder)
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return rows


def sign_in_headers(app: FastAPI, role: Role) -> dict[str, str]:
    """A cookie header for a fresh session holding *role*, on a started app."""
    session_id = app.state.session_store.create_session(
        {"username": f"{role.value}-user", "role": role.value, "display_name": role.value}
    )
    return {"Cookie": f"session={session_id}"}
