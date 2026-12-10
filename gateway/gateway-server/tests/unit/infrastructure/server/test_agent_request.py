# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A request is an agent's by its session's auth source, which the client cannot set."""

from __future__ import annotations

import pytest

from src.infrastructure.server.request_context import auth_source_var, is_agent_request

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("source", "agent"),
    [
        ("agent", True),
        ("cloud-assert-agent", True),
        ("session", False),
        ("cloud", False),
        ("dev", False),
        ("unknown", False),
    ],
)
def test_only_an_agent_session_is_an_agent_request(source: str, agent: bool) -> None:
    token = auth_source_var.set(source)
    try:
        assert is_agent_request() is agent
    finally:
        auth_source_var.reset(token)
