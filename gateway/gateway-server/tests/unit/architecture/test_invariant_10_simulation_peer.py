# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant §10: simulation is a peer of infrastructure, not a wrapper.

Simulation modules must not depend on core (use-case layer), api, or
src.infrastructure.server (which holds composition + lifecycle).
Allowed: src.core (domain-layer types only, no use-cases), src.mesh
(peer-sideways for the Wi-SUN/CoAP transport surface),
src.infrastructure.config (settings access).
"""

import re
from pathlib import Path

REPO_SRC = Path(__file__).resolve().parents[3] / "src"
SIM_DIR = REPO_SRC / "simulation"

FORBIDDEN_PATTERNS = [
    re.compile(r"^\s*from\s+src\.core\.[a-z_]+\.use_cases\b"),
    re.compile(r"^\s*import\s+src\.core\.[a-z_]+\.use_cases\b"),
    re.compile(r"^\s*from\s+src\.api\b"),
    re.compile(r"^\s*import\s+src\.api\b"),
    re.compile(r"^\s*from\s+src\.infrastructure\.server\b"),
    re.compile(r"^\s*import\s+src\.infrastructure\.server\b"),
]


def test_simulation_does_not_import_use_cases_or_api():
    if not SIM_DIR.exists():
        return
    offenders: list[tuple[str, int, str]] = []
    for path in SIM_DIR.rglob("*.py"):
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
        "Simulation must not import from core/<ctx>/use_cases/, api/, or infrastructure/server/:\n  "
        + "\n  ".join(f"{r}:{ln} -> {s}" for r, ln, s in offenders)
    )
