# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant §3: only the domain device aggregate owns device state.

Two checks:
  1. No module outside src/core/devices/ may declare a
     `_feature_data: dict[str, dict[...]]` annotated attribute (the
     canonical accumulator field on Node).
  2. No module outside src/core/devices/ may import FeatureAccumulator
     for ownership purposes (only the aggregate may construct one).

This complements test_invariant_3_one_aggregate_per_device.py, which
counts class definitions but does not detect ownership duplication
in non-Node/Device classes.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

REPO_SRC = Path(__file__).resolve().parents[3] / "src"
DOMAIN_DEVICES_DIR = REPO_SRC / "core" / "devices"

FEATURE_DATA_RE = re.compile(r"^\s*_feature_data\s*:\s*dict")
FEATURE_ACCUMULATOR_NAME = "FeatureAccumulator"

ALLOWED_FEATURE_ACCUMULATOR_OWNERS = {
    "src/core/devices/feature_accumulator.py",
    "src/core/devices/node_domain.py",
    # Tests legitimately construct/poke at FeatureAccumulator in unit tests.
    # The test directory is NOT scanned (only src/ is), so no allowance needed there.
}


def _is_under_domain_devices(path: Path) -> bool:
    try:
        path.relative_to(DOMAIN_DEVICES_DIR)
    except ValueError:
        return False
    else:
        return True


def test_no_external_module_declares_feature_data_dict() -> None:
    """Only the domain Node aggregate may have a `_feature_data: dict[...]` field."""
    offenders: list[tuple[str, int, str]] = []
    for path in REPO_SRC.rglob("*.py"):
        if _is_under_domain_devices(path):
            continue
        text = path.read_text()
        for i, line in enumerate(text.splitlines(), start=1):
            if FEATURE_DATA_RE.match(line):
                rel = "src/" + path.relative_to(REPO_SRC).as_posix()
                offenders.append((rel, i, line.strip()))
    assert not offenders, (
        "Architecture Invariant §3 violation: only the core/devices Node aggregate "
        "may declare `_feature_data: dict[...]`. Other modules must read state "
        "via the aggregate, not duplicate it:\n  " + "\n  ".join(f"{r}:{ln} -> {s}" for r, ln, s in offenders)
    )


def test_only_aggregate_imports_feature_accumulator() -> None:
    """Only files in ALLOWED_FEATURE_ACCUMULATOR_OWNERS may import FeatureAccumulator."""
    offenders: list[tuple[str, int, str]] = []
    for path in REPO_SRC.rglob("*.py"):
        rel = "src/" + path.relative_to(REPO_SRC).as_posix()
        if rel in ALLOWED_FEATURE_ACCUMULATOR_OWNERS:
            continue
        try:
            tree = ast.parse(path.read_text())
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                offenders.extend(
                    (rel, node.lineno, f"from ... import {alias.name}")
                    for alias in node.names
                    if alias.name == FEATURE_ACCUMULATOR_NAME
                )
            elif isinstance(node, ast.Import):
                # `import src.core.devices.feature_accumulator` is allowed
                # only by the allowlist; if it reached here it's an offender.
                offenders.extend(
                    (rel, node.lineno, f"import {alias.name}")
                    for alias in node.names
                    if alias.name.endswith("feature_accumulator")
                )
    assert not offenders, (
        "Architecture Invariant §3 violation: FeatureAccumulator may only be "
        "imported by the core/devices aggregate (Node):\n  " + "\n  ".join(f"{r}:{ln} -> {s}" for r, ln, s in offenders)
    )
