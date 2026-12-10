# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The firmware rollout settings save, at the HTTP boundary, over a settings file.

What an operator's client sees: a save reads back, a first save on a gateway
that has never had a settings file writes one, and a save that cannot be
stored is refused with the storage cause in words, never a bare server error
carrying an errno. A refused save leaves the settings in force untouched: the
file is replaced whole or not at all, and no half-written temporary file is
left beside it.

``get_settings`` is overridden to point the settings file into the test's own
folder; the real device path is pinned by the deploy tests.
"""

from __future__ import annotations

import errno
import json
import os
import stat
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_current_user
from src.api.routers.firmware_settings_routes import router
from src.infrastructure.config import get_settings
from src.infrastructure.errors import ApiError, api_error_handler
from tests._signed_in import sign_in

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit

URL = "/api/v1/firmware/settings"

# Every value differs from its default, so a read-back proves the save.
SAVED = {
    "maxConcurrent": 7,
    "maxRetries": 5,
    "autoRetryEnabled": False,
    "autoRetryDelaySec": 420,
    "commitRejoinTimeoutSec": 1500,
    "wisunRatePps": 0.4,
    "wisunFragSize": 1024,
    "threadRatePps": 1.2,
    "threadFragSize": 512,
}
DEFAULTS = {
    "maxConcurrent": 10,
    "maxRetries": 3,
    "autoRetryEnabled": True,
    "autoRetryDelaySec": 300,
    "commitRejoinTimeoutSec": 1800,
    "wisunRatePps": 0.5,
    "wisunFragSize": 640,
    "threadRatePps": 0.9,
    "threadFragSize": 640,
}


def _client(settings_path: Path) -> TestClient:
    app = sign_in(FastAPI())
    app.include_router(router, prefix="/api/v1/firmware")
    app.add_exception_handler(ApiError, api_error_handler)  # type: ignore[arg-type]
    app.dependency_overrides[get_settings] = lambda: SimpleNamespace(FIRMWARE_SETTINGS_PATH=str(settings_path))
    # Saving firmware settings is an owner's job; the reads are a viewer's.
    app.dependency_overrides[get_current_user] = lambda: {"username": "owner", "role": "owner"}
    return TestClient(app, raise_server_exceptions=False)


def _read(client: TestClient) -> dict[str, Any]:
    resp = client.get(URL)
    assert resp.status_code == 200, resp.text
    return dict(resp.json()["data"]["settings"])


def _assert_refused_with_cause(resp: Any, *cause_words: str) -> str:
    """The save was refused as a storage failure whose detail names the cause."""
    assert resp.status_code == 507, f"expected 507 Insufficient Storage, got {resp.status_code}: {resp.text}"
    body = resp.json()
    assert body["type"] == "urn:problem-type:storage-error"
    detail = str(body["detail"])
    assert "[Errno" not in detail, f"the detail carries a raw errno: {detail}"
    for word in cause_words:
        assert word in detail, f"{word!r} missing from the detail: {detail}"
    return detail


def test_a_save_reads_back(tmp_path: Path) -> None:
    client = _client(tmp_path / "firmware_settings.json")

    resp = client.post(URL, json=SAVED)

    assert resp.status_code == 200, resp.text
    assert _read(client) == SAVED


def test_the_reply_carries_the_defaults(tmp_path: Path) -> None:
    client = _client(tmp_path / "firmware_settings.json")
    assert client.post(URL, json=SAVED).status_code == 200

    resp = client.get(URL)

    assert resp.json()["data"]["defaults"] == DEFAULTS


def test_a_save_that_names_some_settings_keeps_the_others(tmp_path: Path) -> None:
    """A client that knows fewer settings (an older page) does not reset the rest."""
    client = _client(tmp_path / "firmware_settings.json")
    assert client.post(URL, json=SAVED).status_code == 200

    assert client.post(URL, json={"maxConcurrent": 12}).status_code == 200

    assert _read(client) == {**SAVED, "maxConcurrent": 12}


@pytest.mark.parametrize(
    "bad",
    [{"wisunRatePps": 4.5}, {"threadRatePps": 3.7}, {"threadFragSize": 642}, {"wisunFragSize": 1212}],
)
def test_a_multicast_setting_outside_its_mesh_limits_is_refused(tmp_path: Path, bad: dict[str, Any]) -> None:
    client = _client(tmp_path / "firmware_settings.json")

    assert client.post(URL, json=bad).status_code == 422
    assert _read(client) == DEFAULTS


def test_a_gateway_with_no_settings_file_reads_defaults_then_saves(tmp_path: Path) -> None:
    """An upgraded gateway has a data folder but has never had a settings file."""
    path = tmp_path / "firmware_settings.json"
    client = _client(path)
    assert not path.exists()

    assert _read(client) == DEFAULTS
    assert client.post(URL, json=SAVED).status_code == 200

    assert json.loads(path.read_text()) == SAVED
    assert stat.S_IMODE(path.stat().st_mode) == 0o644, "the file is not readable as a plain write leaves it"
    assert _read(_client(path)) == SAVED, "a new app over the same file reads the save"


def test_a_missing_folder_is_named_and_not_created(tmp_path: Path) -> None:
    """On a gateway the folder is the data volume; creating it would hide a missing mount."""
    folder = tmp_path / "not-mounted"
    client = _client(folder / "firmware_settings.json")

    resp = client.post(URL, json=SAVED)

    _assert_refused_with_cause(resp, "does not exist", str(folder))
    assert not folder.exists(), "the save created the folder"
    assert _read(client) == DEFAULTS


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores folder permissions")
def test_a_folder_the_server_may_not_write_is_named(tmp_path: Path) -> None:
    folder = tmp_path / "read-only"
    folder.mkdir()
    folder.chmod(0o555)
    try:
        resp = _client(folder / "firmware_settings.json").post(URL, json=SAVED)
    finally:
        folder.chmod(0o755)

    _assert_refused_with_cause(resp, "may not write", str(folder))
    assert list(folder.iterdir()) == []


def test_a_failed_save_leaves_the_previous_settings_whole(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A full disk at the moment of the save: the old file stays, nothing half-written is left."""
    path = tmp_path / "firmware_settings.json"
    client = _client(path)
    assert client.post(URL, json=SAVED).status_code == 200
    before = path.read_bytes()

    def disk_full(*_args: object, **_kwargs: object) -> None:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(os, "replace", disk_full)
    resp = client.post(URL, json={**SAVED, "maxConcurrent": 13})
    monkeypatch.undo()

    _assert_refused_with_cause(resp, "no space left", str(tmp_path))
    assert path.read_bytes() == before, "the previous settings file was changed"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["firmware_settings.json"], "a temporary file was left"
    assert _read(client) == SAVED
