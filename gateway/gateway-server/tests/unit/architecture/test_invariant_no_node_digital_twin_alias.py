# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture: NodeDigitalTwin is a removed alias; do not re-introduce.

Every consumer imports TransportNodeProxy from src.mesh.node_proxy.
"""

from pathlib import Path

REPO_SRC = Path(__file__).resolve().parents[3] / "src"


def test_no_node_digital_twin_symbol_in_source() -> None:
    offenders: list[tuple[str, int, str]] = []
    for path in REPO_SRC.rglob("*.py"):
        text = path.read_text()
        for i, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            # Allow the literal in docstrings via the triple-quote check.
            if stripped.startswith(('"""', "'''")):
                continue
            if "NodeDigitalTwin" in line:
                rel = path.relative_to(REPO_SRC.parent).as_posix()
                offenders.append((rel, i, stripped))
    assert not offenders, "NodeDigitalTwin alias is removed; use TransportNodeProxy instead:\n  " + "\n  ".join(
        f"{r}:{ln} -> {s}" for r, ln, s in offenders
    )
