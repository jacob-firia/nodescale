# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant §1: src/core/ never writes to FastAPI app.state.

Composition-root rule. The permitted writer is ``src/app.py``'s lifespan.
Core use-case code returns values; the composition root performs the
assignment.
"""

import re
from pathlib import Path

REPO_SRC = Path(__file__).resolve().parents[3] / "src"
CORE_DIR = REPO_SRC / "core"

# Match `app.state.<name> =` — write only, not read.
WRITE_PATTERN = re.compile(r"\bapp\.state\.[A-Za-z_][a-z0-9_]*\s*=")


def test_core_layer_does_not_write_app_state() -> None:
    offenders: list[tuple[str, int, str]] = []
    for path in CORE_DIR.rglob("*.py"):
        text = path.read_text()
        for i, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if WRITE_PATTERN.search(line):
                rel = path.relative_to(REPO_SRC.parent).as_posix()
                offenders.append((rel, i, stripped))
    assert not offenders, (
        "src/core/ must not write to FastAPI app.state. The composition root "
        "(src/app.py's lifespan) is the only writer:\n  " + "\n  ".join(f"{r}:{ln} -> {s}" for r, ln, s in offenders)
    )
