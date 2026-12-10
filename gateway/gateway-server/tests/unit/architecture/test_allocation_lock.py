# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture invariant: the allocation locks match the data model's fragments.

The checks are in ``tests/_allocation_lock.py``; this runs them over the core's
lock (``shared/feature_allocation.lock.yaml``) and the lock of each pack under
``packs/``, against the model the framework's fragments assemble.

A drifted lock fails with the lines to change. Regenerate the derivable
sections (each lock's property inventory) from ``gateway/gateway-server``:

    UPDATE_ALLOCATION_LOCK=1 uv run pytest tests/unit/architecture/test_allocation_lock.py

then review the diff and commit it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests._allocation_lock import (
    FRAMEWORK_REGEN_COMMAND,
    GENERATED_BEGIN,
    GENERATED_END,
    AllocationLockChecks,
    LockTree,
    feature_set_problems,
    meaning_changes,
    position_problems,
    property_key_problems,
    property_tombstone_problems,
    regenerate_on_request,
)

# The framework's root: tests/unit/architecture/<this file> -> nodescale/.
FRAMEWORK_ROOT = Path(__file__).resolve().parents[5]
TREE = LockTree(FRAMEWORK_ROOT)


@pytest.fixture(autouse=True, scope="module")
def _maybe_update_lock() -> None:
    """``UPDATE_ALLOCATION_LOCK=1`` regenerates the derivable sections before the checks read them."""
    regenerate_on_request(TREE, FRAMEWORK_REGEN_COMMAND)


class TestAllocationLock(AllocationLockChecks):
    """The core's lock and every pack lock under ``packs/``, against the framework's fragments."""

    tree = TREE
    regen_command = FRAMEWORK_REGEN_COMMAND


def test_the_check_reads_every_pack_lock() -> None:
    """The check covers the core's lock and each lock under ``packs/``, none left out."""
    on_disk = sorted(path.resolve() for path in FRAMEWORK_ROOT.glob("packs/*/feature_allocation.lock.yaml"))
    assert on_disk, "no pack lock under packs/"
    assert TREE.paths == [TREE.core, *on_disk]


class TestMeaningChangeDetection:
    """The move and vanish check itself, against a synthetic committed inventory."""

    @staticmethod
    def _text_with(inventory: str) -> str:
        return f"head\n{GENERATED_BEGIN}\n{inventory}{GENERATED_END}\n"

    def test_a_renamed_key_is_a_move(self) -> None:
        text = self._text_with("property_inventory:\n  node:\n    notUptime: 4\n")
        problems = meaning_changes(text, {"retired_properties": {}})
        assert any("key 4 MOVED" in p for p in problems), problems

    def test_a_vanished_key_needs_a_tombstone(self) -> None:
        text = self._text_with("property_inventory:\n  node:\n    ghost: 63\n")
        assert any("gone without a tombstone" in p for p in meaning_changes(text, {"retired_properties": {}}))
        assert meaning_changes(text, {"retired_properties": {"node": {63: "ghost"}}}) == []


class TestARenameReadsAsARename:
    """A lock and a model that name one set differently, every key the same.

    The core's lock with the base set called ``basis`` throughout stands for
    a model that gives its base set a name its lock does not yet: each check
    finds the set by its pack and key, so it reports the rename once and
    still checks every property, tombstone and position.
    """

    @pytest.fixture(autouse=True)
    def _tree(self, tmp_path: Path) -> None:
        """The framework's locks in ``tmp_path``, the core's naming the base set ``basis``."""
        # Only where the lock gives the set's name (a section key, a set's
        # name): the word also appears in the lock's prose.
        self.text = re.sub(r"(?m)(^\s+|name: )node\b(?! )", r"\1basis", TREE.core.read_text(encoding="utf-8"))
        renamed = LockTree(tmp_path)
        renamed.core.parent.mkdir(parents=True)
        renamed.core.write_text(self.text, encoding="utf-8")
        for path in TREE.paths[1:]:
            copy = tmp_path / path.relative_to(FRAMEWORK_ROOT)
            copy.parent.mkdir(parents=True)
            copy.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        self.lock = renamed.merged()

    def test_the_set_reads_as_renamed(self) -> None:
        problems = feature_set_problems(self.lock)
        assert len(problems) == 1, problems
        assert "set key 1 is RENAMED: the lock says 'basis', features_desc.py says 'node'" in problems[0]

    def test_its_properties_tombstones_and_position_are_still_checked(self) -> None:
        text, lock = self.text, self.lock
        assert meaning_changes(text, lock) == []
        assert property_key_problems(lock) == []
        assert property_tombstone_problems(lock) == []
        assert position_problems(lock) == []

    def test_a_moved_property_of_the_renamed_set_is_still_found(self) -> None:
        text, lock = self.text, self.lock
        moved = text.replace("    uptime: 4\n", "    notUptime: 4\n")
        assert any("basis property key 4 MOVED" in p for p in meaning_changes(moved, lock))

    def test_an_inventory_heading_no_row_records_is_refused(self) -> None:
        text, lock = self.text, self.lock
        heading = f"{GENERATED_BEGIN}\nproperty_inventory:\n"
        stale = text.replace(heading + "  basis:", heading + "  ghost:")
        assert stale != text
        assert any("names 'ghost', which no feature_sets row records" in p for p in meaning_changes(stale, lock))
