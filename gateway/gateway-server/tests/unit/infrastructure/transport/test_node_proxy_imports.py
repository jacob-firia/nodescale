# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Invariant: node_proxy.py must NOT import PropertySyncManager or
PropertySyncState from the mesh_svc_support module.

PropertySyncManager is not needed in this file (the factory in mesh_gateway.py
creates the real instance and passes it into the constructor).
PropertySyncState is imported from the domain layer (commands_domain) rather
than the application-layer re-export, to preserve the
infrastructure→domain-only dependency direction enforced by .importlinter.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


def test_node_proxy_imports_property_sync_from_domain_layer() -> None:
    path = Path(__file__).resolve().parents[4] / "src/mesh/node_proxy.py"
    tree = ast.parse(path.read_text())
    seen = {
        (node.module, alias.name) for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for alias in node.names
    }
    # Stale mesh_svc_support imports are gone.
    assert ("src.infrastructure.transport.mesh_svc_support", "PropertySyncManager") not in seen
    assert ("src.infrastructure.transport.mesh_svc_support", "PropertySyncState") not in seen
    # PropertySyncState comes from the domain layer (no layering violation).
    assert ("src.core.devices.use_cases.commands.commands_domain", "PropertySyncState") in seen
