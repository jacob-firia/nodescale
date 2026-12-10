# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant §4: transport does not own / mutate domain aggregates.

Two checks:
  1. Transport classes must not CONSTRUCT a domain aggregate and store it
     as an instance attribute (`self.X = DomainType(...)`).
  2. Transport classes must not RECEIVE a domain aggregate as a parameter
     and store it as an instance attribute (`def __init__(self, reg:
     DomainAggregate): self.reg = reg`). Storing the parameter implies
     the transport will mutate it later — Invariant §4 requires the
     domain phase of ingestion to own those mutations.

DOMAIN_AGGREGATE_NAMES enumerates the ownership types whose escape into
transport would be a violation.
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
TRANSPORT_DIR = REPO / "src" / "infrastructure" / "transport"

DOMAIN_AGGREGATE_NAMES = {
    "FeatureAccumulator",
    "Node",
    "NodeRegistry",
    "DeviceRegistry",
    "Device",
}


def _is_self_attribute(target: ast.expr) -> bool:
    return isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == "self"


def _instance_attribute_assignments(tree: ast.AST) -> list[tuple[int, str]]:
    """Find every `self.<attr> = <expr>` and return (line, expr_source).

    Covers plain assignments (ast.Assign) and annotated assignments
    (ast.AnnAssign like `self.x: T = expr`).
    """
    out: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            out.extend((node.lineno, ast.unparse(node.value)) for target in node.targets if _is_self_attribute(target))
        elif isinstance(node, ast.AnnAssign) and _is_self_attribute(node.target) and node.value is not None:
            out.append((node.lineno, ast.unparse(node.value)))
    return out


def _annotation_name(annotation: ast.expr | None) -> str | None:
    """Return the name part of a type annotation, ignoring Optional/| None."""
    if annotation is None:
        return None
    if isinstance(annotation, ast.Name):
        return annotation.id
    if isinstance(annotation, ast.Attribute):
        return annotation.attr
    if isinstance(annotation, ast.Subscript):
        return _annotation_name(annotation.value)
    if isinstance(annotation, ast.BinOp):  # X | None / X | Y
        for side in (annotation.left, annotation.right):
            name = _annotation_name(side)
            if name and name in DOMAIN_AGGREGATE_NAMES:
                return name
    if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
        # Forward reference: the annotation is a string literal.
        # Strip generic brackets and pipe-union to inspect the head name.
        head = annotation.value.split("[", 1)[0].split("|", 1)[0].strip()
        return head.rsplit(".", 1)[-1]
    return None


def _params_typed_as_aggregate(func: ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, str]:
    """Return {param_name: aggregate_type_name} for every domain-typed param."""
    out: dict[str, str] = {}
    args = func.args
    for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
        type_name = _annotation_name(arg.annotation)
        if type_name and type_name in DOMAIN_AGGREGATE_NAMES:
            out[arg.arg] = type_name
    return out


def test_transport_does_not_construct_domain_aggregates() -> None:
    """Original check: `self.X = DomainType(...)` is forbidden."""
    offenders: list[tuple[str, int, str]] = []
    for path in TRANSPORT_DIR.rglob("*.py"):
        if path.name == "__init__.py":
            continue
        tree = ast.parse(path.read_text())
        for line, expr_src in _instance_attribute_assignments(tree):
            for name in DOMAIN_AGGREGATE_NAMES:
                if f"{name}(" in expr_src:
                    rel = path.relative_to(REPO).as_posix()
                    offenders.append((rel, line, expr_src))
    assert not offenders, (
        "Architecture Invariant §4 violation (constructor): transport modules "
        "construct and own domain aggregate types. The domain phase of the "
        "ingestion pipeline must own these:\n  " + "\n  ".join(f"{r}:{ln} -> {e}" for r, ln, e in offenders)
    )


def _scan_func_for_aggregate_storage(
    func: ast.FunctionDef | ast.AsyncFunctionDef,
    rel: str,
) -> list[tuple[str, int, str]]:
    """Scan a function body for `self.X = <aggregate-typed-param>` assignments."""
    aggregate_params = _params_typed_as_aggregate(func)
    if not aggregate_params:
        return []
    found: list[tuple[str, int, str]] = []
    for stmt in ast.walk(func):
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if (
                    _is_self_attribute(target)
                    and isinstance(stmt.value, ast.Name)
                    and stmt.value.id in aggregate_params
                ):
                    attr_name = target.attr  # type: ignore[union-attr]
                    found.append(
                        (
                            rel,
                            stmt.lineno,
                            f"self.{attr_name} = {stmt.value.id}  "
                            f"# param typed as {aggregate_params[stmt.value.id]}",
                        )
                    )
        elif (
            isinstance(stmt, ast.AnnAssign)
            and _is_self_attribute(stmt.target)
            and isinstance(stmt.value, ast.Name)
            and stmt.value.id in aggregate_params
        ):
            attr_name = stmt.target.attr  # type: ignore[union-attr]
            found.append(
                (
                    rel,
                    stmt.lineno,
                    f"self.{attr_name}: ... = {stmt.value.id}  " f"# param typed as {aggregate_params[stmt.value.id]}",
                )
            )
    return found


def test_transport_does_not_store_domain_aggregates_from_parameters() -> None:
    """Strengthened check: receiving a domain aggregate via __init__ and
    storing it as `self.X = aggregate` is also forbidden — implies
    mutation of domain state from outside the domain phase.
    """
    offenders: list[tuple[str, int, str]] = []
    for path in TRANSPORT_DIR.rglob("*.py"):
        if path.name == "__init__.py":
            continue
        tree = ast.parse(path.read_text())
        rel = path.relative_to(REPO).as_posix()
        for cls in ast.walk(tree):
            if not isinstance(cls, ast.ClassDef):
                continue
            for func in cls.body:
                if not isinstance(func, ast.FunctionDef | ast.AsyncFunctionDef):
                    continue
                offenders.extend(_scan_func_for_aggregate_storage(func, rel))
    assert not offenders, (
        "Architecture Invariant §4 violation (parameter ownership): transport "
        "classes accept a domain aggregate via __init__/method parameter and "
        "store it as an instance attribute. Pass it through (call-and-return) "
        "instead of holding ownership:\n  " + "\n  ".join(f"{r}:{ln} -> {e}" for r, ln, e in offenders)
    )
