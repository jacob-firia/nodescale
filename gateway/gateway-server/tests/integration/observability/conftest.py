# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Shared fixtures for observability integration tests."""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from src.core.observability.use_cases.command_ring import CommandRing
from src.core.observability.use_cases.device_event_ring import DeviceEventRing


@pytest.fixture
def mock_app() -> FastAPI:
    app = FastAPI()
    app.state.device_event_ring = DeviceEventRing(capacity=10)
    app.state.command_ring = CommandRing(capacity=10)
    return app
