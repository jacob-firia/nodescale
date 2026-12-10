# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Invariant 15: DiagBuffer cannot be reintroduced.

Reported changes are read from the unified ``DeviceEventRing`` filtered by
``event_kind=REPORTED_CHANGE``, not from a separate ``DiagBuffer``. This
invariant keeps ``DiagBuffer`` out:

  1. No module ``diag_buffer.py`` exists in
     ``src/core/observability/use_cases/``.
  2. No production module under ``src/`` may import from
     ``src.core.observability.use_cases.diag_buffer`` or reference the
     ``DiagBuffer`` symbol — comments and docstrings (which legitimately
     document the historical migration) are excluded.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


REPO_ROOT = Path(__file__).resolve().parents[3]
REPO_SRC = REPO_ROOT / "src"

FORBIDDEN_PATH = REPO_SRC / "core" / "observability" / "use_cases" / "diag_buffer.py"
FORBIDDEN_IMPORT = re.compile(
    r"\b(?:from|import)\s+src\.core\.observability\.use_cases\.diag_buffer\b",
)
FORBIDDEN_SYMBOL = re.compile(r"\bDiagBuffer\b")


def _docstring_line_set(source_text: str) -> set[int]:
    """Return the 0-indexed line numbers inside a triple-quoted docstring.

    Triple-quoted prose may name the banned symbol to explain what replaces
    it; a naive substring scan would flag every such comment.
    """
    in_docstring = False
    quote_marker = ""
    docstring_lines: set[int] = set()
    for i, line in enumerate(source_text.splitlines()):
        if not in_docstring:
            for marker in ('"""', "'''"):
                if marker in line:
                    if line.count(marker) >= 2:
                        docstring_lines.add(i)
                        break
                    in_docstring = True
                    quote_marker = marker
                    docstring_lines.add(i)
                    break
        else:
            docstring_lines.add(i)
            if quote_marker and quote_marker in line:
                in_docstring = False
                quote_marker = ""
    return docstring_lines


@pytest.mark.unit
def test_diag_buffer_file_does_not_exist() -> None:
    """The retired module file must not be reintroduced."""
    assert not FORBIDDEN_PATH.exists(), f"DiagBuffer is not part of the gateway; {FORBIDDEN_PATH} must not exist."


@pytest.mark.unit
def test_no_module_imports_diag_buffer() -> None:
    """No production module under src/ may import from the retired path or
    reference the retired symbol (comments and docstrings excluded)."""
    offenders: list[tuple[str, int, str]] = []
    for py in REPO_SRC.rglob("*.py"):
        rel = "src/" + py.relative_to(REPO_SRC).as_posix()
        source_text = py.read_text(encoding="utf-8")
        docstring_lines = _docstring_line_set(source_text)
        for i, line in enumerate(source_text.splitlines()):
            if i in docstring_lines:
                continue
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if FORBIDDEN_IMPORT.search(line) or FORBIDDEN_SYMBOL.search(line):
                offenders.append((rel, i + 1, stripped))
    assert not offenders, (
        "DiagBuffer references must be removed from production code "
        "(query the unified DeviceEventRing filtered by REPORTED_CHANGE "
        "instead). Offending references:\n" + "\n".join(f"  {rel}:{ln}: {body}" for rel, ln, body in offenders)
    )
