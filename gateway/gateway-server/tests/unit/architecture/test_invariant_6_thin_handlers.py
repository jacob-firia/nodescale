# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant §6: route handlers are thin.

Thin = the handler function body is at most ``MAX_STMT`` statements
(excluding docstring) and contains no business rules or DTO assembly.

A handler's logic lives in a query or command module, not in the route
handler. This test guards against regressions.
"""

import ast
from pathlib import Path

REPO_SRC = Path(__file__).resolve().parents[3] / "src"
ROUTERS_DIR = REPO_SRC / "interfaces" / "routers"
MAX_STMT = 5


def _is_route_handler(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(
        isinstance(d, ast.Call)
        and isinstance(d.func, ast.Attribute)
        and d.func.attr in ("get", "post", "put", "delete", "patch", "options")
        for d in node.decorator_list
    )


def test_route_handlers_are_thin():
    fat: list[tuple[str, str, int]] = []
    for path in ROUTERS_DIR.rglob("*.py"):
        if path.name == "__init__.py":
            continue
        try:
            tree = ast.parse(path.read_text())
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and _is_route_handler(node):
                stmts = [s for s in node.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
                if len(stmts) > MAX_STMT:
                    rel = path.relative_to(REPO_SRC.parent).as_posix()
                    fat.append((rel, node.name, len(stmts)))
    assert not fat, (
        f"Route handlers exceeding {MAX_STMT}-statement budget — move their logic into query or command modules:\n  "
        + "\n  ".join(f"{p}::{n} -> {s} statements" for p, n, s in fat)
    )
