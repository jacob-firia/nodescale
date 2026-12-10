# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The agent token file: revocation by key, revocations kept across a restart, old records dropped."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from src.infrastructure.auth.agent_token_registry import AgentTokenRegistry

if TYPE_CHECKING:
    from pathlib import Path

NOW = 1_800_000_000


def _registry(path: Path, now: int = NOW) -> AgentTokenRegistry:
    return AgentTokenRegistry(path, clock=lambda: now)


def _old_file(path: Path) -> None:
    """A file as a gateway that minted its own agent tokens left it: a record, a revoked token, a revoked key."""
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "tokens": [
                    {
                        "jti": "minted",
                        "role": "operator",
                        "label": "assistant",
                        "issued_at": NOW,
                        "expires_at": NOW + 3600,
                        "kid": "agent-k1",
                        "minted_by": "olive",
                    }
                ],
                "revoked": {"cloud-jti": NOW + 3600, "gone-jti": NOW - 1},
                "revoked_kids": ["cloud-k0"],
            }
        )
    )


def test_a_revoked_key_survives_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "agent_tokens.json"
    _registry(path).revoke_key("agent-k1")
    reloaded = _registry(path)
    assert reloaded.is_revoked("any-jti", "agent-k1")
    assert not reloaded.is_revoked("any-jti", "agent-k2")
    assert oct(path.stat().st_mode & 0o777) == "0o600"


def test_an_old_files_revocations_still_hold(tmp_path: Path) -> None:
    path = tmp_path / "agent_tokens.json"
    _old_file(path)
    registry = _registry(path)
    assert registry.is_revoked("cloud-jti", "cloud-k1")
    assert registry.is_revoked("any-jti", "cloud-k0")
    assert not registry.is_revoked("minted", "agent-k1")


def test_the_next_write_drops_minted_records_and_expired_revocations(tmp_path: Path) -> None:
    path = tmp_path / "agent_tokens.json"
    _old_file(path)
    _registry(path).revoke_key("cloud-k2")
    document = json.loads(path.read_text())
    assert "tokens" not in document
    assert document["revoked"] == {"cloud-jti": NOW + 3600}
    assert document["revoked_kids"] == ["cloud-k0", "cloud-k2"]


def test_an_unreadable_file_refuses_every_agent(tmp_path: Path) -> None:
    path = tmp_path / "t.json"
    path.write_text("{not json")
    assert _registry(path).is_revoked("any", "any-kid")


def test_the_refuse_every_agent_marker_is_never_saved_as_a_key(tmp_path: Path) -> None:
    path = tmp_path / "t.json"
    path.write_text("{not json")
    registry = _registry(path)
    registry.revoke_key("k")
    # The marker that refuses every agent stays in memory and is never saved as a key id.
    assert registry.is_revoked("any", "any-kid")
    assert json.loads(path.read_text())["revoked_kids"] == ["k"]
