# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Detect class names defined in multiple modules under src/.

Some duplication is legitimate (e.g. two NodeRegistry implementations for
different contexts). The check focuses on the core domain types, each of
which has one definition.
"""

import ast
from collections import defaultdict
from pathlib import Path

REPO_SRC = Path(__file__).resolve().parents[3] / "src"

WATCHED_NAMES = {
    "BulkJobOrchestrator",
    "PropertySyncManager",
    "PropertySyncState",
    "AlarmState",
    "AlarmEvent",
    "Device",
    "DeviceRegistry",
    "Node",
    "NodeRegistry",
    "FeatureAccumulator",
}

# (class_name, src-relative path) pairs that are known and accepted.
ALLOWED = {
    ("NodeRegistry", "src/simulation/mock/core/node_registry.py"),
    ("NodeRegistry", "src/core/devices/node_domain.py"),
    (
        "PropertySyncManager",
        "src/core/devices/use_cases/property_sync_manager.py",
    ),
    (
        "PropertySyncState",
        "src/core/devices/use_cases/commands/commands_domain.py",
    ),
}


def test_allowed_set_has_no_mesh_svc_support_entries() -> None:
    """No ALLOWED entry may reference mesh_svc_support.py, which is not in the
    tree."""
    for _name, path in ALLOWED:
        assert "mesh_svc_support" not in path, (
            f"ALLOWED still references mesh_svc_support.py ({path}); "
            "remove the entry."
        )


def test_no_unexpected_duplicate_definitions() -> None:
    sites: dict[str, list[str]] = defaultdict(list)
    for path in REPO_SRC.rglob("*.py"):
        try:
            tree = ast.parse(path.read_text())
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name in WATCHED_NAMES:
                rel = path.relative_to(REPO_SRC.parent).as_posix()
                sites[node.name].append(rel)

    failures = []
    for name, paths in sites.items():
        unique = set(paths)
        if len(unique) > 1:
            unexpected = [p for p in unique if (name, p) not in ALLOWED]
            if len(unexpected) > 1:
                failures.append((name, sorted(unexpected)))

    assert not failures, "Duplicate class definitions detected (each should have one definition):\n  " + "\n  ".join(
        f"{n}: {ps}" for n, ps in failures
    )
