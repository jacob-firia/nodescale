# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant §2: core domain purity at runtime.

The *pure-domain* subdirectories within each core context (entities/,
rules/, constants/, exceptions/, features/, aggregate/, schemas/) must
not import from src.infrastructure, src.api, src.simulation, or
src.features at RUNTIME.

The use_cases/ subdirectory in each context is the application-layer
orchestration slice; it is permitted to call into src.infrastructure
(e.g. persistence models, config, supervised tasks). Use-cases are
therefore EXCLUDED from this scan.

Imports guarded by `if TYPE_CHECKING:` are always allowed (they are
erased at runtime and only feed type checkers).

Allowed runtime targets for pure-domain code:
  - src.core.*    (core-internal: domain types across contexts)
  - src.shared.*  (cross-cutting protocol/data definitions)
  - src.mesh.*    (peer sideways for Wi-SUN/CoAP transport types)
  - stdlib + third-party

This complements the import-linter `domain_purity` contract, which has
three documented `ignore_imports` carve-outs for runtime upward imports
that this test must report. Once those source files are fixed (Tasks
2a-2c below), the carve-outs may be pruned from .importlinter.
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO_SRC = Path(__file__).resolve().parents[3] / "src"
CORE_DIR = REPO_SRC / "core"

FORBIDDEN_PREFIXES = (
    "src.infrastructure",
    "src.api",
    "src.simulation",
    "src.features",
)


def _module_path(node: ast.ImportFrom | ast.Import) -> list[str]:
    """Return the dotted modules referenced by an Import / ImportFrom node."""
    if isinstance(node, ast.ImportFrom):
        if node.level != 0 or node.module is None:
            return []
        return [node.module]
    return [alias.name for alias in node.names]


def _is_typechecking_block(stmt: ast.stmt) -> bool:
    """True if `stmt` is `if TYPE_CHECKING: ...` (or `if typing.TYPE_CHECKING: ...`)."""
    if not isinstance(stmt, ast.If):
        return False
    test = stmt.test
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
        return True
    return bool(
        isinstance(test, ast.Attribute)
        and isinstance(test.value, ast.Name)
        and test.value.id == "typing"
        and test.attr == "TYPE_CHECKING"
    )


def _runtime_imports(tree: ast.AST) -> list[tuple[int, str]]:
    """Yield every (lineno, module_dotted_name) import that runs at runtime."""
    typechecking_lines: set[int] = set()
    for node in ast.walk(tree):
        if _is_typechecking_block(node):
            for inner in ast.walk(node):
                if isinstance(inner, ast.Import | ast.ImportFrom):
                    typechecking_lines.add(inner.lineno)

    out: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import | ast.ImportFrom):
            continue
        if node.lineno in typechecking_lines:
            continue
        out.extend((node.lineno, module) for module in _module_path(node))
    return out


def _is_use_cases_path(path: Path) -> bool:
    """Return True if the path lives inside a use_cases/ subtree.

    Use-cases are the application-layer orchestration slice within each
    core context. They are permitted to import from src.infrastructure
    and are excluded from the domain purity check.
    """
    return "use_cases" in path.parts


def test_domain_does_not_import_outer_layers_at_runtime() -> None:
    offenders: list[tuple[str, int, str]] = []
    for path in CORE_DIR.rglob("*.py"):
        if _is_use_cases_path(path):
            continue
        try:
            tree = ast.parse(path.read_text())
        except SyntaxError:
            continue
        for line, module in _runtime_imports(tree):
            if any(module == p or module.startswith(p + ".") for p in FORBIDDEN_PREFIXES):
                rel = path.relative_to(REPO_SRC.parent).as_posix()
                offenders.append((rel, line, module))
    assert not offenders, (
        "Architecture Invariant §2 violation: domain modules import from outer "
        "layers at runtime (TYPE_CHECKING-guarded imports are allowed):\n  "
        + "\n  ".join(f"{r}:{ln} -> {m}" for r, ln, m in offenders)
    )
