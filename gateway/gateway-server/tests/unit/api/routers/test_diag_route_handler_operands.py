# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Operand order on the diag routes that take more than one collaborator.

Each command must reach its handler with the *right collaborators in the right
positions*. Six of these handlers take two or three same-typed ``Any``
positionals, so transposing ``store`` and ``node_registry`` type-checks, runs,
and returns a plausible wrong answer.

The rest of the routes' contract is asserted elsewhere and not duplicated here:

- an unbound collaborator → ``test_diag_routes.py``'s 503 matrix (the route
  raises ``ApiError``);
- the command's existence → the route table itself, and the registration-parity
  test in the same file;
- the ``node-cli`` verb allowlist → ``test_node_cli_literal_matches_allowlist``:
  ``verb`` arrives as one query parameter and FastAPI's ``Literal`` 422s anything
  unlisted before handler code runs.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.routers import diag_routes
from src.infrastructure.errors import ApiError, api_error_handler

pytestmark = pytest.mark.unit

_MAC = "00:00:5E:EF:10:00:00:AD"


def _client(**state: Any) -> TestClient:
    """A minimal app carrying the diag routes and the given ``app.state``."""
    app = FastAPI()
    app.add_exception_handler(ApiError, api_error_handler)  # type: ignore[arg-type]
    bare = APIRouter(prefix="/api/v1/diag")
    diag_routes.register_diag_routes(bare)
    app.include_router(bare)
    for key, value in state.items():
        setattr(app.state, key, value)
    return TestClient(app, raise_server_exceptions=False)


class _Recorder:
    """Stands in for a handler and captures the positional operands it got."""

    def __init__(self, result: Any = None) -> None:
        self.seen: tuple[Any, ...] | None = None
        self._result = result if result is not None else {"ok": True}

    def __call__(self, *args: Any) -> Any:
        self.seen = args
        return self._result


class _AsyncRecorder(_Recorder):
    async def __call__(self, *args: Any) -> Any:  # type: ignore[override]
        self.seen = args
        return self._result


def _patch(monkeypatch: pytest.MonkeyPatch, name: str, rec: _Recorder) -> None:
    monkeypatch.setattr(diag_routes.diag_handlers, name, rec)


# ── Multi-collaborator handlers ──────────────────────────────────────────────


def test_node_cli_passes_mesh_verb_address_store(monkeypatch: pytest.MonkeyPatch) -> None:
    """``query`` is the address and ``store`` trails the verb — not the reverse."""
    rec = _AsyncRecorder()
    _patch(monkeypatch, "handle_node_cli", rec)
    mesh, store = SimpleNamespace(k="mesh"), SimpleNamespace(k="store")

    response = _client(mesh_service=mesh, store=store).get(f"/api/v1/diag/node-cli/{_MAC}?verb=net")

    assert response.status_code == 200
    assert rec.seen == (mesh, "net", _MAC, store)


# ── Single-collaborator handlers whose sub-view rides an args list ───────────


def test_ondemand_passes_mac_directly_not_as_an_args_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """``handle_ondemand`` kept a scalar second parameter, not the ``args`` list."""
    rec = _Recorder()
    _patch(monkeypatch, "handle_ondemand", rec)
    mesh = SimpleNamespace(k="mesh")

    assert _client(mesh_service=mesh).get(f"/api/v1/diag/ondemand?mac={_MAC}").status_code == 200
    assert rec.seen == (mesh, _MAC)

    rec.seen = None
    assert _client(mesh_service=mesh).get("/api/v1/diag/ondemand").status_code == 200
    assert rec.seen == (mesh, None)
