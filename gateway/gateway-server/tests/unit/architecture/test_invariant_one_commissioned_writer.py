# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Commissioned state changes in exactly one place.

Separate writers of commissioned state drift apart: one writes the record
twice and logs an audit row, another reaches past the service layer and logs
nothing, a third touches the record alone. ``set_commissioned`` is the one
path, and a setter only stays "the one path" if adding a second writer is loud.

The subject is the device property, because the device is the record of
service. A check keyed on the literal string ``is_commissioned`` would be blind
to a module that told the *device* it was in service without recording who did
it — which is the write that actually moves a panel.

This test pins the set of modules allowed to write ``node.commissioned``.
Adding a new writer turns it red with a pointer at the setter — which is the
point. If the new writer is legitimate, the fix is to say so here, in one line,
next to the reason.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from src.core.devices.constants.commissioned_property import (
    COMMISSIONED_FEATURE_SET,
    COMMISSIONED_PROPERTY,
)

pytestmark = pytest.mark.unit

REPO_SRC = Path(__file__).resolve().parents[3] / "src"

# Both spellings a write can use: the literal, and the constant that names it.
# Keyed off the constants module so a rename moves this test with the code.
FEATURE_SET_NAMES = frozenset({COMMISSIONED_FEATURE_SET, "COMMISSIONED_FEATURE_SET"})
PROPERTY_NAMES = frozenset({COMMISSIONED_PROPERTY, "COMMISSIONED_PROPERTY"})

# Every module allowed to write the property, and why. Anything else must go
# through src/core/devices/use_cases/commands/set_commissioned.py.
ALLOWED_WRITERS: dict[str, str] = {
    # The one audited setter: device write + stamp + actor + audit row.
    "core/devices/use_cases/commands/set_commissioned.py": "the setter itself",
    # Mock-world fixtures. These fabricate a commissioned world for e2e setup
    # and scrub it between test files — they deliberately skip the commissioning
    # flow, so the setter's guarantees (an actor, an audit row) would be fiction.
    "api/routers/dev_mocknet_routes.py": "e2e fixtures for the mock mesh",
}


def _key_name(node: ast.expr | None) -> str | None:
    """The name a dict key spells, whether written as a literal or a constant."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _writes_the_property(tree: ast.Module) -> bool:
    """True if the module builds a ``{node: {commissioned: ...}}`` payload.

    That nesting is the shape every property write takes — ``set_device_properties``
    and the mesh client below it both take it — so it catches a write however the
    call is spelled. Reading the property back, comparing it, or copying it into
    a response is not a write and does not match.
    """
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values, strict=True):
            if _key_name(key) not in FEATURE_SET_NAMES or not isinstance(value, ast.Dict):
                continue
            if any(_key_name(inner) in PROPERTY_NAMES for inner in value.keys):
                return True
    return False


def _actual_writers() -> set[str]:
    found: set[str] = set()
    for py in REPO_SRC.rglob("*.py"):
        text = py.read_text(encoding="utf-8")
        if COMMISSIONED_PROPERTY not in text:
            continue
        if _writes_the_property(ast.parse(text)):
            found.add(py.relative_to(REPO_SRC).as_posix())
    return found


def test_only_the_audited_setter_changes_commissioned_state() -> None:
    unexpected = _actual_writers() - set(ALLOWED_WRITERS)
    assert not unexpected, (
        "these modules write node.commissioned without going through the "
        "audited setter:\n  " + "\n  ".join(sorted(unexpected)) + "\n\n"
        "Commissioning a device means: the device is told, the stamp and actor "
        "are recorded, and an audit row names who did it. Call "
        "src.core.devices.use_cases.commands.set_commissioned.set_commissioned "
        "instead — or add the module to ALLOWED_WRITERS with the reason it is "
        "exempt."
    )


def test_the_allowlist_has_no_dead_entries() -> None:
    """A stale exemption reads as sanctioned debt that no longer exists."""
    stale = set(ALLOWED_WRITERS) - _actual_writers()
    assert not stale, (
        "these modules no longer write node.commissioned and should be dropped "
        "from ALLOWED_WRITERS:\n  " + "\n  ".join(sorted(stale))
    )


def test_the_setter_is_where_the_allowlist_says_it_is() -> None:
    """Guards the pointer in every failure message above."""
    setter = REPO_SRC / "core/devices/use_cases/commands/set_commissioned.py"
    assert setter.is_file()
    assert "def set_commissioned(" in setter.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("label", "source", "expected"),
    [
        (
            "literal spelling",
            'set_device_properties(store, mesh, wp, {"node": {"commissioned": True}})',
            True,
        ),
        (
            "constant spelling",
            "set_device_properties(store, mesh, wp, " "{COMMISSIONED_FEATURE_SET: {COMMISSIONED_PROPERTY: True}})",
            True,
        ),
        (
            "reading it back is not a write",
            'entry = snapshot.entries.get("node", {}).get("commissioned")',
            False,
        ),
        (
            "a neighbouring property is not this one",
            'set_device_properties(store, mesh, wp, {"node": {"lat": 1}})',
            False,
        ),
        (
            "the same name under another feature set is not this one",
            'set_device_properties(store, mesh, wp, {"envsns": {"commissioned": True}})',
            False,
        ),
    ],
)
def test_the_guard_sees_a_fabricated_writer(label: str, source: str, expected: bool) -> None:
    """The detector's own smoke test.

    An architecture guard that silently stopped matching would read as a green
    invariant while the invariant went unenforced, so each spelling it must
    catch — and each near miss it must ignore — is exercised directly.
    """
    assert _writes_the_property(ast.parse(source)) is expected, label
