# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant §11: core-layer code must not call aggregate
domain methods on objects returned by mesh_service.get_node().

mesh_service.get_node() returns a TransportNodeProxy — a transport-layer
object that exposes connectivity + property-write helpers only. Methods
like get_feature_set() and get_feature_data() belong to the domain Node
aggregate, accessed via node_registry. Calling them on the get_node
result is a layering violation that raises AttributeError at runtime.
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
APPLICATION_DIR = REPO / "src" / "core"

FORBIDDEN_ON_TRANSPORT_RESULT = {"get_feature_set", "get_feature_data"}


def _calls_get_node(expr: ast.expr) -> bool:
    return isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute) and expr.func.attr == "get_node"


def _find_violations(tree: ast.AST) -> list[tuple[int, str]]:
    violations: list[tuple[int, str]] = []
    for func in ast.walk(tree):
        if not isinstance(func, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        get_node_vars: dict[str, int] = {}
        for stmt in ast.walk(func):
            if isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if isinstance(target, ast.Name) and _calls_get_node(stmt.value):
                        get_node_vars[target.id] = stmt.lineno
            elif (
                isinstance(stmt, ast.AnnAssign)
                and isinstance(stmt.target, ast.Name)
                and stmt.value is not None
                and _calls_get_node(stmt.value)
            ):
                get_node_vars[stmt.target.id] = stmt.lineno
        violations.extend(
            (
                call.lineno,
                f"{call.func.value.id}.{call.func.attr}() called on "
                f"result of get_node() (assigned at line "
                f"{get_node_vars[call.func.value.id]})",
            )
            for call in ast.walk(func)
            if (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.func.attr in FORBIDDEN_ON_TRANSPORT_RESULT
                and isinstance(call.func.value, ast.Name)
                and call.func.value.id in get_node_vars
            )
        )
    return violations


def test_application_layer_does_not_call_aggregate_methods_on_transport_proxy() -> None:
    offenders: list[tuple[str, int, str]] = []
    for path in APPLICATION_DIR.rglob("*.py"):
        if path.name == "__init__.py":
            continue
        tree = ast.parse(path.read_text())
        rel = "src/core/" + path.relative_to(APPLICATION_DIR).as_posix()
        for line, msg in _find_violations(tree):
            offenders.append((rel, line, msg))

    assert not offenders, (
        "Architecture Invariant §11 violation: core code calls domain "
        "aggregate methods on objects returned by mesh_service.get_node(). "
        "Use node_registry.get(device_id) to obtain the domain Node aggregate "
        "for feature data reads.\n  " + "\n  ".join(f"{r}:{ln} -> {msg}" for r, ln, msg in offenders)
    )
