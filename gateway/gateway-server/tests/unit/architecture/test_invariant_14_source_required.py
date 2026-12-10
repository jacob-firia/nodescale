# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Invariant 14: source attribution is required at production call sites.

Every call to ``set_device_properties`` / ``set_single_property`` must
supply a ``source`` keyword argument (operator subsystem + actor) so the
audit trail can tag the DeviceEvent it emits with full
attribution. A call site that omits ``source=`` or passes ``source=None``
falls back to the unattributed default branch — the value still
propagates, but the audit trail loses the who/what.

This AST scan over ``src/`` catches drift introduced by future
contributions. It does NOT execute call sites — it only checks that
every call site is shaped to opt into attribution.

The ``set_device_properties`` definition site itself naturally accepts a
``source=None`` default (so legacy callers compile), so it appears in
the allowlist below. PSM internals upgrade ``None`` to canonical
attribution via ``source_taxonomy`` fallbacks, so they're allowlisted
too. The mesh service's ``set_desired_property`` forwards ``None`` when
its caller didn't supply, so it's the third allowlisted site. Every
other ``src/`` reference must opt into attribution.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


REPO_ROOT = Path(__file__).resolve().parents[3]
REPO_SRC = REPO_ROOT / "src"

# Call-site substrings the scanner watches for. Both functions take the
# same ``source=`` kwarg, so the check is uniform.
_CALLS_REQUIRING_SOURCE: tuple[str, ...] = (
    "set_device_properties(",
    "set_single_property(",
)

# Files allowed to define / forward ``source=None``. Listed by posix
# path relative to the gateway-server root so the suffix match is exact.
_ALLOWED_NONE_FILES: frozenset[str] = frozenset(
    [
        # The defining function itself accepts None for back-compat.
        "src/core/devices/use_cases/commands/set_device_properties.py",
        # PSM internals upgrade None via fallbacks before emitting events.
        "src/core/devices/use_cases/property_sync_manager.py",
        # Mesh service forwards None when caller didn't supply.
        "src/mesh/service.py",
        # Mesh transport proxy forwards source kwargs to the PSM unchanged.
        "src/mesh/node_proxy.py",
    ]
)


_CALL_NAMES: frozenset[str] = frozenset(call.rstrip("(") for call in _CALLS_REQUIRING_SOURCE)


def _production_calls() -> list[tuple[str, int, ast.Call]]:
    """Every call to a source-requiring function in ``src/``, outside the allowlist.

    Parsed rather than pattern-matched: a call's argument list can span any
    number of lines (a nested property dict easily runs past ten), and prose
    that merely names the function in a docstring or comment is not a call.
    """
    found: list[tuple[str, int, ast.Call]] = []
    for py in REPO_SRC.rglob("*.py"):
        rel = "src/" + py.relative_to(REPO_SRC).as_posix()
        if rel in _ALLOWED_NONE_FILES:
            continue
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None
            if name in _CALL_NAMES:
                found.append((rel, node.lineno, node))
    return found


def _source_keyword(call: ast.Call) -> ast.keyword | None:
    return next((kw for kw in call.keywords if kw.arg == "source"), None)


@pytest.mark.unit
def test_no_source_omission_at_production_call_sites() -> None:
    """Every set_device_properties / set_single_property call site must
    pass ``source=...`` somewhere within its argument list."""
    offenders = [
        (rel, line, ast.unparse(call.func)) for rel, line, call in _production_calls() if _source_keyword(call) is None
    ]

    assert not offenders, (
        "set_device_properties / set_single_property must always be called "
        "with a source=... kwarg (operator subsystem + actor).\n\n"
        "Offending call sites:\n" + "\n".join(f"  {rel}:{ln}: {body}" for rel, ln, body in offenders)
    )


@pytest.mark.unit
def test_no_explicit_source_none_at_production_call_sites() -> None:
    """No production call site may pass ``source=None`` to the public API.

    The allowlist covers files that legitimately forward None internally;
    every other caller must commit to attribution.
    """
    offenders = [
        (rel, line, ast.unparse(call.func))
        for rel, line, call in _production_calls()
        if (kw := _source_keyword(call)) is not None and isinstance(kw.value, ast.Constant) and kw.value.value is None
    ]

    assert not offenders, (
        "Production call sites must not pass ``source=None`` — pick the "
        "subsystem + actor that authored the change, or move the call into "
        "the allowlist with an explanation.\n\n"
        "Offending call sites:\n" + "\n".join(f"  {rel}:{ln}: {body}" for rel, ln, body in offenders)
    )
