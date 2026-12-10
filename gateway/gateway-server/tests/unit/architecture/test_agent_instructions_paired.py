# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Every AGENTS.md has a CLAUDE.md beside it that is a symlink to it.

The framework's instructions live in AGENTS.md, the file coding agents other
than Claude Code read. Claude Code reads CLAUDE.md, and ignores AGENTS.md
wherever a CLAUDE.md sits in the start folder or above it, which is the case
when this repository is checked out inside another. So each AGENTS.md needs a
CLAUDE.md beside it that Claude Code reads as the same text.

It must be a symlink, not a file holding `@AGENTS.md`. Claude Code loads the
CLAUDE.md of the start folder and of every folder above it, but treats an
`@` import whose target is outside the start folder as an external import,
and loads none until someone approves external imports for the project. A
non-interactive run never asks. So in a session started below the folder,
an import there brings in nothing, while a symlink is read as the file
itself, in a standalone clone and in a checkout inside another alike.
"""

from __future__ import annotations

import os
from pathlib import Path

# The checkout root: tests/unit/architecture/ is three folders inside the
# gateway server, which is two inside the checkout.
ROOT = Path(__file__).resolve().parents[5]
TARGET = "AGENTS.md"
# Folders no instruction file is looked for in: dependencies, caches, builds.
PRUNE = {".git", "node_modules", ".venv", "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache", "build", "dist"}


def _instruction_folders() -> tuple[list[Path], list[Path]]:
    """Folders holding an AGENTS.md, and folders whose CLAUDE.md links to AGENTS.md."""
    agents: list[Path] = []
    links: list[Path] = []
    for folder, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in PRUNE]
        here = Path(folder)
        if TARGET in files:
            agents.append(here)
        claude = here / "CLAUDE.md"
        if "CLAUDE.md" in files and claude.is_symlink() and str(claude.readlink()) == TARGET:
            links.append(here)
    return agents, links


def _describe(claude: Path) -> str:
    if claude.is_symlink():
        return f"a symlink to {str(claude.readlink())!r}"
    if claude.is_file():
        return "a file, not a symlink"
    return "missing"


def test_every_agents_md_has_its_symlink() -> None:
    agents, _ = _instruction_folders()
    assert agents, "no AGENTS.md found: the walk is not looking at the checkout"
    wrong = []
    for folder in agents:
        claude = folder / "CLAUDE.md"
        if not (claude.is_symlink() and str(claude.readlink()) == TARGET):
            wrong.append(f"{folder.relative_to(ROOT)}: CLAUDE.md is {_describe(claude)}")
    assert not wrong, "each AGENTS.md needs a CLAUDE.md beside it made with `ln -s AGENTS.md CLAUDE.md`:\n" + "\n".join(
        wrong
    )


def test_every_symlink_has_its_agents_md() -> None:
    _, links = _instruction_folders()
    dangling = [str(folder.relative_to(ROOT)) for folder in links if not (folder / TARGET).is_file()]
    assert not dangling, "a CLAUDE.md symlink to AGENTS.md needs an AGENTS.md beside it:\n" + "\n".join(dangling)
