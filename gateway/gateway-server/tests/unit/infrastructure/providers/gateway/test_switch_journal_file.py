# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the journal a change of network name keeps on disk.

A switch stops the mesh radio, rewrites its config and clears its storage.
If gateway-server stops partway, the journal it left says which change was
running and at what step, so the next start can say so instead of leaving
the operator to guess.
"""

from __future__ import annotations

import stat
from typing import TYPE_CHECKING

import pytest

from src.core.gateway.exceptions import WsbrdWriteError
from src.core.gateway.ports import SwitchJournalPort
from src.infrastructure.providers.gateway.switch_journal_file import JOURNAL_FILE, SwitchJournalFile

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


def test_is_the_port() -> None:
    assert isinstance(SwitchJournalFile("/nowhere"), SwitchJournalPort)


def test_no_journal_when_no_change_runs(tmp_path: Path) -> None:
    assert SwitchJournalFile(tmp_path).load() is None


def test_saves_loads_and_clears(tmp_path: Path) -> None:
    journal = SwitchJournalFile(tmp_path)
    journal.save({"jobId": "a", "step": "stop"})
    journal.save({"jobId": "a", "step": "clear"})
    assert journal.load() == {"jobId": "a", "step": "clear"}
    assert stat.S_IMODE((tmp_path / JOURNAL_FILE).stat().st_mode) == 0o600
    assert sorted(p.name for p in tmp_path.iterdir()) == [JOURNAL_FILE]

    journal.clear()
    journal.clear()
    assert journal.load() is None
    assert list(tmp_path.iterdir()) == []


def test_a_save_that_cannot_be_written_says_so(tmp_path: Path) -> None:
    with pytest.raises(WsbrdWriteError, match=JOURNAL_FILE):
        SwitchJournalFile(tmp_path / "absent").save({"jobId": "a"})


@pytest.mark.parametrize(("text", "error"), [("{not json", ValueError), ("[1, 2]", TypeError)])
def test_a_journal_that_is_not_an_object_is_an_error(tmp_path: Path, text: str, error: type[Exception]) -> None:
    (tmp_path / JOURNAL_FILE).write_text(text)
    with pytest.raises(error, match=JOURNAL_FILE):
        SwitchJournalFile(tmp_path).load()
