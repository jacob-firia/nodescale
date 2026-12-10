# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant §1: src/shared/ is a cross-cutting leaf.

`src/shared/` holds cross-cutting types (shared schemas) that are imported
by every layer. To preserve unidirectional flow, it must not import from
`src/core/`, `src/infrastructure/`, `src/api/`, or `src/simulation/`.
"""

import re
from pathlib import Path

REPO_SRC = Path(__file__).resolve().parents[3] / "src"
SHARED_DIR = REPO_SRC / "shared"

FORBIDDEN_PATTERNS = [
    re.compile(r"^\s*from\s+src\.core\b"),
    re.compile(r"^\s*import\s+src\.core\b"),
    re.compile(r"^\s*from\s+src\.infrastructure\b"),
    re.compile(r"^\s*import\s+src\.infrastructure\b"),
    re.compile(r"^\s*from\s+src\.api\b"),
    re.compile(r"^\s*import\s+src\.api\b"),
    re.compile(r"^\s*from\s+src\.simulation\b"),
    re.compile(r"^\s*import\s+src\.simulation\b"),
]


def test_shared_does_not_import_higher_layers() -> None:
    if not SHARED_DIR.exists():
        return
    offenders: list[tuple[str, int, str]] = []
    for path in SHARED_DIR.rglob("*.py"):
        text = path.read_text()
        for i, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            for pat in FORBIDDEN_PATTERNS:
                if pat.match(line):
                    rel = path.relative_to(REPO_SRC.parent).as_posix()
                    offenders.append((rel, i, stripped))
                    break
    assert not offenders, (
        "src/shared/ must not import from core/, infrastructure/, "
        "api/, or simulation/:\n  " + "\n  ".join(f"{r}:{ln} -> {s}" for r, ln, s in offenders)
    )
