# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant §8: one write function.

Every device property write must go through
set_device_properties / set_single_property (the canonical write function).
Direct calls to mesh_service.set_desired_property bypass the write-observer
notification and the expedited poll scheduling, so they are forbidden
outside the canonical write module itself and its lower-level backing.
"""

import re
from pathlib import Path

REPO_SRC = Path(__file__).resolve().parents[3] / "src"

# Modules legitimately allowed to call mesh_service.set_desired_property:
# - The canonical write function itself
# - The transport layer that backs it
# - The mesh sync manager wrapper (application-layer delegation to the PSM,
#   not a bypass — MeshSyncManager.set_desired_property delegates to
#   self._psm.set_desired_property which is the PropertySyncManager)
# - The mesh service shim that defines the method
# - The bare-mesh test CLI (gateway-cli), which runs no gateway server: it
#   writes through the node proxy, with no store or observer to bypass
ALLOWED_FILES = {
    "cli/mesh/gateway_client.py",
    "core/devices/use_cases/commands/set_device_properties.py",
    "core/devices/use_cases/property_sync_manager.py",
    "mesh/service.py",
    "mesh/node_proxy.py",
    "mesh/gateway.py",
}

CALL_PATTERN = re.compile(r"\.set_desired_property\s*\(")


def test_no_bypass_of_canonical_write_function():
    offenders: list[tuple[str, int, str]] = []
    for path in REPO_SRC.rglob("*.py"):
        rel = path.relative_to(REPO_SRC).as_posix()
        if rel in ALLOWED_FILES:
            continue
        # Skip simulation (which reproduces real mesh behavior in-process).
        if rel.startswith("simulation/"):
            continue
        text = path.read_text()
        for i, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if CALL_PATTERN.search(line):
                offenders.append((rel, i, stripped))
    assert not offenders, (
        "Architecture Invariant §8 violation: the following lines bypass the "
        "canonical write function. Use set_device_properties or "
        "set_single_property instead:\n  " + "\n  ".join(f"{r}:{ln} -> {t}" for r, ln, t in offenders)
    )
