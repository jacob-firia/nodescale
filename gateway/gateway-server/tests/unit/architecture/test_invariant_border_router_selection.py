# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture invariant: one module chooses the border router.

import-linter's ``border_router_adapter_selection`` contract keeps every module
but the factory from importing the concrete adapter modules. The concrete
clients the adapters wrap — the D-Bus and mock topology readers and control
clients — live in modules that also define their ABCs or value types, which
callers may import legitimately, so a module-level rule cannot see them. This test checks names:
outside the adapter package and the modules that define them, no source file
may name a concrete border-router class. A module that does is making the
wsbrd-or-mock choice a second time, and the next border router would have to
find it.
"""

from __future__ import annotations

import ast
from pathlib import Path

GATEWAY_SERVER = Path(__file__).resolve().parents[3]
SCANNED_ROOTS = ("src", "packages", "products")

CONCRETE_NAMES = frozenset(
    {
        "DBusTopologyClient",
        "MockTopologyClient",
        "DBusBorderRouterControlClient",
        "MockBorderRouterControlClient",
        "WsbrdBorderRouterAdapter",
        "MockBorderRouterAdapter",
        "OpenThreadBorderRouterAdapter",
        "OpenThreadTopologyClient",
        "OpenThreadRCPManager",
    }
)

# The modules allowed to name them: where they are defined, and the adapter
# package whose job is to wrap and select them.
ALLOWED = frozenset(
    {
        "src/mesh/topology_client.py",
        "src/mesh/border_router_control.py",
        "src/mesh/border_router/wsbrd.py",
        "src/mesh/border_router/wsbrd_dbus.py",
        "src/mesh/border_router/openthread.py",
        "src/mesh/border_router/mock.py",
        "src/mesh/border_router/factory.py",
    }
)


def _named(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.alias):
            names.add(node.name.rsplit(".", 1)[-1])
    return names & CONCRETE_NAMES


def test_only_the_adapter_package_names_a_concrete_border_router() -> None:
    offenders: dict[str, set[str]] = {}
    for root in SCANNED_ROOTS:
        for path in (GATEWAY_SERVER / root).rglob("*.py"):
            rel = path.relative_to(GATEWAY_SERVER).as_posix()
            if rel in ALLOWED:
                continue
            found = _named(ast.parse(path.read_text(encoding="utf-8"), filename=rel))
            if found:
                offenders[rel] = found
    assert not offenders, (
        "Only src/mesh/border_router/ may name a concrete border-router class; build one "
        "through src.mesh.border_router.factory instead:\n  "
        + "\n  ".join(f"{rel}: {sorted(names)}" for rel, names in sorted(offenders.items()))
    )


def test_the_allowlist_names_real_files() -> None:
    """A renamed module must not leave a stale exemption behind."""
    missing = sorted(rel for rel in ALLOWED if not (GATEWAY_SERVER / rel).is_file())
    assert not missing, f"stale allowlist entries: {missing}"
