# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Connector settings: what is accepted, what an owner's change keeps, and the private file."""

from __future__ import annotations

import json
import stat
from typing import TYPE_CHECKING

import pytest

from src.core.connector.settings import (
    ConnectorSettings,
    ConnectorSettingsError,
    ConnectorStorageError,
    SettingsFile,
    merge,
    validate,
)

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    "url",
    [
        "http://receiver.example/in",
        "ftp://receiver.example/in",
        "https://user:pw@receiver.example/in",
        "https:///nohost",
        "https://receiver.example/in#frag",
        "https://receiver.example:99999/",
        "not a url",
    ],
)
def test_urls_refused(url: str) -> None:
    with pytest.raises(ConnectorSettingsError):
        validate(ConnectorSettings(url=url), allow_http=False)


def test_http_only_where_allowed() -> None:
    validate(ConnectorSettings(url="http://127.0.0.1:8090/in"), allow_http=True)
    validate(ConnectorSettings(enabled=True, url="https://receiver.example/in"), allow_http=False)


def test_on_needs_a_url_and_the_interval_is_bounded() -> None:
    with pytest.raises(ConnectorSettingsError):
        validate(ConnectorSettings(enabled=True), allow_http=False)
    for interval in (9, 3601):
        with pytest.raises(ConnectorSettingsError):
            validate(ConnectorSettings(heartbeat_interval_s=interval), allow_http=False)
    with pytest.raises(ConnectorSettingsError):
        validate(ConnectorSettings(token="a\nb"), allow_http=False)


def test_merge_keeps_the_token_unless_told() -> None:
    stored, new = "s3cret", "n3w"
    current = ConnectorSettings(url="https://a.example/", token=stored)
    assert merge(current, url="https://b.example/").token == stored
    assert merge(current, token="").token == stored
    assert merge(current, token=new).token == new
    assert merge(current, clear_token=True).token == ""
    assert merge(current, enabled=True).enabled is True


def test_public_view_never_carries_the_token() -> None:
    view = ConnectorSettings(url="https://a.example/", token="s3cret").public_view()
    assert view == {"enabled": False, "url": "https://a.example/", "token_set": True, "heartbeat_interval_s": 60}
    assert "s3cret" not in json.dumps(view)


def test_the_file_is_private_and_round_trips(tmp_path: Path) -> None:
    f = SettingsFile(tmp_path / "connector.json")
    assert f.load() == ConnectorSettings()
    saved = ConnectorSettings(enabled=True, url="https://a.example/", token="s3cret", heartbeat_interval_s=30)
    f.save(saved)
    assert stat.S_IMODE((tmp_path / "connector.json").stat().st_mode) == 0o600
    assert f.load() == saved
    assert [p.name for p in tmp_path.iterdir()] == ["connector.json"]


def test_the_save_never_creates_the_folder(tmp_path: Path) -> None:
    with pytest.raises(ConnectorStorageError):
        SettingsFile(tmp_path / "missing" / "connector.json").save(ConnectorSettings())
    assert not (tmp_path / "missing").exists()


def test_an_unreadable_file_means_off(tmp_path: Path) -> None:
    (tmp_path / "connector.json").write_text("[1, 2")
    assert SettingsFile(tmp_path / "connector.json").load() == ConnectorSettings()
