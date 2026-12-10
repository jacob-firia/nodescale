# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture invariant: source modules must not carry refactor-history markers.

Comments and docstrings should describe what the code DOES, not how the
code GOT there. This test fails if it finds any of:

  - "Phase 3.x" sub-version markers (e.g. "Phase 3.1", "Phase 3.6")
  - "Extracted from <…>" provenance lines
  - "Moved from src/<…>" provenance lines

A bare "Phase N" (no sub-version) is allowed: a label with current
architectural meaning is fine. If you need to write
about how a module got to its current shape, put it in a commit message,
not in the source.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_SRC = Path(__file__).resolve().parents[3] / "src"

# Patterns that indicate stale refactor history rather than current behaviour.
# Each pattern is a (compiled regex, human-readable name) pair.
_FORBIDDEN_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"Phase\s+3\.[0-9]"), "Phase 3.x sub-version marker"),
    (re.compile(r"Extracted from\b"), "'Extracted from …' provenance line"),
    (re.compile(r"Moved from\s+src/"), "'Moved from src/…' provenance line"),
)

# Files that are allowed to mention the patterns. Use this sparingly — only
# for the test file itself and for any source file with a documented
# justification. Each entry is the path relative to REPO_SRC.parent.
_ALLOWED: frozenset[str] = frozenset(
    {
        # The test file talks about the patterns by name.
        "tests/unit/architecture/test_invariant_no_refactor_markers.py",
    }
)


def test_no_refactor_markers_in_source() -> None:
    offenders: list[tuple[str, int, str, str]] = []
    for path in REPO_SRC.rglob("*.py"):
        rel = path.relative_to(REPO_SRC.parent).as_posix()
        if rel in _ALLOWED:
            continue
        try:
            text = path.read_text()
        except (OSError, UnicodeDecodeError):
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            for pattern, name in _FORBIDDEN_PATTERNS:
                if pattern.search(line):
                    offenders.append((rel, lineno, name, line.strip()))
    assert not offenders, (
        "Source files contain stale refactor-history markers (describe "
        "what the code does, not how it got there — put refactor "
        "narratives in commit messages or ADRs):\n  "
        + "\n  ".join(f"{p}:{ln} [{name}] -> {snippet}" for p, ln, name, snippet in offenders)
    )
