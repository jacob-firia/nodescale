# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Agent topics: the framework's guide and each framework pack's ``spec.agent`` folder.

Both are checked with ``nodescale pack check``'s topic rules, and neither may use a word of
a pack's domain (a pack's ``domain-words.txt``): such a topic belongs in that pack.

The word lists are read from ``packs/*/domain-words.txt`` in this repository and in the one
that includes it, when the parent folder holds a ``packs/`` folder: a product includes the
framework as a folder of its own repository, and its packs sit beside that folder. With no
list anywhere, the check is skipped and says so.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import pytest

SDK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SDK, "src"))

pytest.importorskip("yaml")
pytest.importorskip("jsonschema")

from nodescale_sdk import pack  # noqa: E402

REPO = Path(SDK).parents[2]
GUIDE = REPO / "gateway" / "packages" / "core" / "agent" / "guide"

def _word_files() -> list[Path]:
    roots = [REPO] + ([REPO.parent] if (REPO.parent / "packs").is_dir() else [])
    return sorted({p.resolve() for root in roots for p in root.glob("packs/*/domain-words.txt")})


def _words(files: list[Path] | None = None) -> list[str]:
    lines = (
        line.strip()
        for path in (_word_files() if files is None else files)
        for line in path.read_text(encoding="utf-8").splitlines()
    )
    return [line for line in lines if line and not line.startswith("#")]


def _matcher(words: list[str]) -> re.Pattern[str]:
    alternatives = "|".join(r"\s+".join(map(re.escape, w.split())) for w in words)
    return re.compile(rf"\b(?:{alternatives})(?:s|es|ed|ing)?\b", re.IGNORECASE)


def _topic_folders() -> list[Path]:
    packs = sorted(p / "agent" for p in (REPO / "packs").iterdir() if (p / "agent").is_dir())
    return [GUIDE, *packs]


def test_the_framework_guide_follows_the_topic_rules() -> None:
    assert pack.agent_topic_problems(GUIDE, "guide") == []


@pytest.mark.parametrize("folder", _topic_folders(), ids=lambda p: p.relative_to(REPO).as_posix())
def test_no_topic_uses_a_domain_word(folder: Path) -> None:
    words = _words()
    if not words:
        pytest.skip("no pack beside the framework lists domain words")
    matcher = _matcher(words)
    found = [
        f"{topic.relative_to(REPO)}:{n}: {m.group(0)!r}"
        for topic in sorted(folder.glob("*.md"))
        for n, line in enumerate(topic.read_text(encoding="utf-8").splitlines(), 1)
        for m in matcher.finditer(line)
    ]
    assert found == []


@pytest.mark.parametrize(
    ("text", "hit"),
    [
        ("Move each widget to rest.", True),
        ("Widgets rested overnight.", True),
        ("the gear  box", True),
        ("A restaurant and a widgetry.", False),
        ("Pull every node's values.", False),
    ],
)
def test_the_matcher_finds_whole_words_and_their_endings(text: str, hit: bool) -> None:
    assert bool(_matcher(["widget", "rest", "gear box"]).search(text)) is hit


def test_word_lists_are_read_from_every_pack(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a" / "domain-words.txt").write_text("# a comment\nwidget\n", encoding="utf-8")
    (tmp_path / "b" / "domain-words.txt").write_text("gear box\n\n", encoding="utf-8")
    files = sorted(tmp_path.glob("*/domain-words.txt"))
    assert _words(files) == ["widget", "gear box"]


def test_the_word_list_names_words_only() -> None:
    assert all(re.fullmatch(r"[a-z0-9]+( [a-z0-9]+)*", w) for w in _words())
