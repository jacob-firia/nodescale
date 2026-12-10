# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant §28: _aiocoap_patches is the sole assignment site for
RecvmsgSelectorDatagramTransport._fatal_error across src/.

Prevents future contributors from inlining aiocoap patches outside the
dedicated module, which would break the central patch-management contract:
one module owns every patch, so the applied set stays auditable in one place.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO_SRC = Path(__file__).resolve().parents[3] / "src"
PATCH_MODULE = REPO_SRC / "mesh" / "_aiocoap_patches.py"


def test_fatal_error_assigned_only_in_patch_module() -> None:
    """_fatal_error must be assigned in exactly one place: _aiocoap_patches.py.

    Scans every .py file under src/ (except _aiocoap_patches.py itself) for:
    - Attribute assignment: RecvmsgSelectorDatagramTransport._fatal_error = ...
    - setattr call:         setattr(RecvmsgSelectorDatagramTransport, "_fatal_error", ...)

    If you need to add a NEW aiocoap patch, add it to _aiocoap_patches.py, not
    inline elsewhere — the module is the single audit point for the patch set.
    """
    # Pattern 1: direct attribute assignment
    assign_pattern = re.compile(r"RecvmsgSelectorDatagramTransport\s*\.\s*_fatal_error\s*=")
    # Pattern 2: setattr call
    setattr_pattern = re.compile(r'setattr\s*\(\s*RecvmsgSelectorDatagramTransport\s*,\s*["\']_fatal_error["\']')

    offenders: list[str] = []
    for path in REPO_SRC.rglob("*.py"):
        if path.resolve() == PATCH_MODULE.resolve():
            continue  # skip the canonical patch module itself

        text = path.read_text(encoding="utf-8")
        if assign_pattern.search(text) or setattr_pattern.search(text):
            offenders.append(str(path.relative_to(REPO_SRC)))

    assert not offenders, (
        "RecvmsgSelectorDatagramTransport._fatal_error is assigned outside "
        "src/mesh/_aiocoap_patches.py. Add new aiocoap patches to that module. "
        "Offending files:\n  " + "\n  ".join(offenders)
    )


def test_patch_module_contains_the_assignment() -> None:
    """Sanity check: _aiocoap_patches.py must actually contain the assignment.

    If this test fails, the patch was removed from the module (e.g. because
    upstream fixed issue #212). In that case, remove this test file entirely
    and delete _aiocoap_patches.py if no other patches remain.
    """
    text = PATCH_MODULE.read_text(encoding="utf-8")
    assert "RecvmsgSelectorDatagramTransport._fatal_error" in text, (
        "_aiocoap_patches.py no longer assigns _fatal_error. "
        "If the upstream bug is fixed, remove this invariant test and the patch module."
    )
