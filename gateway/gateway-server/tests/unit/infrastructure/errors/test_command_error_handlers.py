# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for CommandError subclass HTTP mappings."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.core.devices.use_cases.commands.command_errors import (
    CommandKindUnsupportedError,
    DuplicateCommandError,
    EmptyTargetSetError,
    InvalidSourceError,
)
from src.infrastructure.errors.handler_registrations import register_domain_exception_handlers

pytestmark = pytest.mark.unit


@pytest.fixture
def app() -> FastAPI:
    _app = FastAPI()
    register_domain_exception_handlers(_app)

    @_app.get("/test/empty")
    def raise_empty() -> None:
        raise EmptyTargetSetError("target_set empty")

    @_app.get("/test/dup")
    def raise_dup() -> None:
        raise DuplicateCommandError("duplicate command_id")

    @_app.get("/test/unsupported")
    def raise_unsupported() -> None:
        raise CommandKindUnsupportedError("no handler for kind")

    @_app.get("/test/invalid")
    def raise_invalid() -> None:
        raise InvalidSourceError("source_actor required for OPERATOR")

    return _app


def test_empty_target_set_returns_400(app: FastAPI) -> None:
    r = TestClient(app).get("/test/empty")
    assert r.status_code == 400


def test_duplicate_command_returns_409(app: FastAPI) -> None:
    r = TestClient(app).get("/test/dup")
    assert r.status_code == 409


def test_kind_unsupported_returns_503(app: FastAPI) -> None:
    r = TestClient(app).get("/test/unsupported")
    assert r.status_code == 503


def test_invalid_source_returns_400(app: FastAPI) -> None:
    r = TestClient(app).get("/test/invalid")
    assert r.status_code == 400
