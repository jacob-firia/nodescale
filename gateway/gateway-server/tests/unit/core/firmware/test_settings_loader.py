# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The firmware settings file is parsed once per version: a save or a hand edit counts from the next read."""

from __future__ import annotations

import json
import os
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest

from src.core.firmware.use_cases import settings_loader
from src.core.firmware.use_cases.schemas.firmware_responses import FirmwareSettings
from src.core.firmware.use_cases.settings_loader import load_firmware_settings, save_firmware_settings

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


@pytest.fixture
def parses(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every text the loader parses, in order."""
    seen: list[str] = []

    def loads(text: str) -> Any:
        seen.append(text)
        return json.loads(text)

    monkeypatch.setattr(settings_loader, "json", SimpleNamespace(loads=loads))
    return seen


def test_an_unchanged_file_is_parsed_once(tmp_path: Path, parses: list[str]) -> None:
    path = tmp_path / "firmware_settings.json"
    path.write_text(json.dumps({"max_concurrent": 7}))
    for _ in range(5):
        assert load_firmware_settings(path).max_concurrent == 7
    assert len(parses) == 1


def test_a_save_counts_from_the_next_read(tmp_path: Path, parses: list[str]) -> None:
    path = tmp_path / "firmware_settings.json"
    save_firmware_settings(path, FirmwareSettings(max_concurrent=7))
    assert load_firmware_settings(path).max_concurrent == 7
    save_firmware_settings(path, FirmwareSettings(max_concurrent=8))
    assert load_firmware_settings(path).max_concurrent == 8
    assert len(parses) == 2


def test_an_edit_by_hand_counts_from_the_next_read(tmp_path: Path) -> None:
    path = tmp_path / "firmware_settings.json"
    path.write_text(json.dumps({"max_concurrent": 7}))
    assert load_firmware_settings(path).max_concurrent == 7
    path.write_text(json.dumps({"max_concurrent": 12}))
    os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 1_000_000_000))
    assert load_firmware_settings(path).max_concurrent == 12


def test_a_missing_or_broken_file_reads_as_the_defaults(tmp_path: Path) -> None:
    path = tmp_path / "firmware_settings.json"
    assert load_firmware_settings(path) == FirmwareSettings()
    path.write_text("{not json")
    assert load_firmware_settings(path) == FirmwareSettings()
    path.write_text(json.dumps({"max_concurrent": 9}))
    assert load_firmware_settings(path).max_concurrent == 9
    path.unlink()
    assert load_firmware_settings(path) == FirmwareSettings()


def test_each_read_is_a_copy_of_its_own(tmp_path: Path) -> None:
    path = tmp_path / "firmware_settings.json"
    path.write_text(json.dumps({"max_concurrent": 7}))
    first = load_firmware_settings(path)
    first.max_concurrent = 40
    assert load_firmware_settings(path).max_concurrent == 7
