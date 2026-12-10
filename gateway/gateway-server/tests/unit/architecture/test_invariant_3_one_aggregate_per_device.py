# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant §3: one aggregate per device.

There must be exactly one Node aggregate class and at most one Device
aggregate class defined in the domain layer.
"""

import ast
from pathlib import Path

DOMAIN_DIR = Path(__file__).resolve().parents[3] / "src" / "core" / "devices"


def _class_occurrences(class_name: str) -> list[str]:
    """Return relative posix paths of files that define a class named class_name."""
    occurrences: list[str] = []
    for path in DOMAIN_DIR.rglob("*.py"):
        try:
            tree = ast.parse(path.read_text())
        except SyntaxError:
            continue
        occurrences.extend(
            path.relative_to(DOMAIN_DIR.parent.parent.parent).as_posix()
            for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef) and node.name == class_name
        )
    return occurrences


def test_node_aggregate_class_singular():
    """The Node class should be defined exactly once in domain/devices/."""
    occurrences = _class_occurrences("Node")
    assert len(occurrences) == 1, f"Node aggregate must be defined once in domain. Found: {occurrences}"


def test_device_aggregate_class_singular():
    """The Device aggregate class should be defined at most once in domain/devices/."""
    occurrences = _class_occurrences("Device")
    assert len(occurrences) <= 1, f"Device aggregate must be defined at most once in domain. Found: {occurrences}"
