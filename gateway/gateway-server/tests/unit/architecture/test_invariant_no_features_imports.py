# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture invariant: there is no src/features/ package."""

import re
from pathlib import Path

REPO_SRC = Path(__file__).resolve().parents[3] / "src"


def test_features_directory_does_not_exist():
    features_dir = REPO_SRC / "features"
    assert not features_dir.exists(), (
        f"src/features/ has been re-introduced at {features_dir}. "
        "All code must live in canonical layers (core/, mesh/, api/, cli/, "
        "infrastructure/, simulation/)."
    )


def test_no_module_imports_src_features():
    pattern = re.compile(r"\b(from|import)\s+src\.features\b")
    offenders = []
    for path in REPO_SRC.rglob("*.py"):
        text = path.read_text()
        for i, line in enumerate(text.splitlines(), start=1):
            if line.strip().startswith("#"):
                continue
            if pattern.search(line):
                offenders.append((path.relative_to(REPO_SRC.parent).as_posix(), i, line.strip()))
    assert not offenders, "Code must not import from src.features:\n  " + "\n  ".join(
        f"{r}:{ln} -> {s}" for r, ln, s in offenders
    )
