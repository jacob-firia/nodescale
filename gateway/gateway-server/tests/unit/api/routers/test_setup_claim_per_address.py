# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Setup-code guessing is limited per address, so one peer cannot keep a new gateway from being claimed.

An address that sends five wrong setup codes inside the minute is refused
(429, with Retry-After) even the right code; a second address claims the
gateway meanwhile with the code its owner holds.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from src.core.auth.first_owner import CodePurpose, display_code
from src.core.auth.one_time_codes import MAX_WRONG_CODES, WRONG_CODE_WINDOW_S
from src.infrastructure.auth.setup_code_store import SetupCodeStore, setup_code_path
from src.infrastructure.config import reset_settings
from tests.unit.api.routers._people import browser, people_app

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    import httpx
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

PASSWORD = "first-owner-password"  # noqa: S105 — test-only credential
WRONG = "2222-2222-2222"


@pytest.fixture
def users_file(tmp_path: Path) -> Path:
    path = tmp_path / "users.json"
    path.write_text("{}")
    return path


@pytest.fixture
def gateway(users_file: Path) -> Iterator[FastAPI]:
    yield people_app(users_file)
    reset_settings()


def claim(client: TestClient, code: str, username: str, peer: str) -> httpx.Response:
    return client.post(
        "/api/v1/setup/claim",
        json={"code": code, "username": username, "password": PASSWORD},
        headers={"x-test-peer": peer},
    )


def test_a_guessing_address_is_refused_while_another_claims_the_gateway(gateway: FastAPI, users_file: Path) -> None:
    code = display_code(SetupCodeStore(setup_code_path(users_file)).issue(CodePurpose.FIRST_OWNER))
    guesser = browser(gateway)
    for _ in range(MAX_WRONG_CODES):
        assert claim(guesser, WRONG, "mallory", "10.0.0.66").status_code == 401

    refused = claim(guesser, code, "mallory", "10.0.0.66")
    assert refused.status_code == 429
    assert refused.json()["type"] == "urn:problem-type:setup-too-many-codes"
    assert refused.headers["retry-after"] == str(int(WRONG_CODE_WINDOW_S))

    owner = browser(gateway)
    claimed = claim(owner, code, "alice", "10.0.0.7")
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["data"]["user"]["role"] == "owner"
