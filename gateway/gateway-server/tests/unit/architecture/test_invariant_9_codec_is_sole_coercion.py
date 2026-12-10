# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant §9: MeshCodec is the sole path for value coercion
between the gateway and the mesh wire.

No module defines its own coercion helper (``coerce_property_value``,
``round_firmware_version``). All property coercion goes through src.mesh.codec.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_SRC = Path(__file__).resolve().parents[3] / "src"

pytestmark = pytest.mark.unit


def test_no_src_module_imports_coerce_property_value() -> None:
    pattern = re.compile(r"from\s+[\w.]+\s+import\s+.*\bcoerce_property_value\b")
    offenders: list[str] = []
    for path in REPO_SRC.rglob("*.py"):
        text = path.read_text()
        if pattern.search(text):
            offenders.append(str(path.relative_to(REPO_SRC)))
    assert not offenders, (
        "coerce_property_value has been retired. Use src.mesh.codec "
        "instead. Offending imports:\n  " + "\n  ".join(offenders)
    )


def test_coerce_property_value_function_removed() -> None:
    """advanced_business.py defines no coerce_property_value helper."""
    path = REPO_SRC / "core/devices/features/advanced/rules/advanced_business.py"
    text = path.read_text()
    assert (
        "def coerce_property_value" not in text
    ), "coerce_property_value function body still present in advanced_business.py"


def test_no_round_firmware_version_helpers() -> None:
    """Firmware-version rounding is handled by MeshCodec._INBOUND_RULES.
    No module defines its own round_firmware_version helper."""
    offenders: list[str] = []
    for path in REPO_SRC.rglob("*.py"):
        text = path.read_text()
        if "def round_firmware_version" in text:
            offenders.append(str(path.relative_to(REPO_SRC)))
    assert not offenders, (
        "round_firmware_version is retired. MeshCodec handles it at the "
        "decode boundary. Remove definitions from:\n  " + "\n  ".join(offenders)
    )


def test_no_src_module_imports_round_firmware_version() -> None:
    """No src module should import round_firmware_version — the codec's
    decode_inbound already normalizes firmware version fields."""
    pattern = re.compile(r"from\s+[\w.]+\s+import\s+[^\n]*\bround_firmware_version\b")
    offenders: list[str] = []
    for path in REPO_SRC.rglob("*.py"):
        text = path.read_text()
        if pattern.search(text):
            offenders.append(str(path.relative_to(REPO_SRC)))
    assert not offenders, (
        "round_firmware_version is retired. Values are codec-normalized at "
        "decode_inbound. Offending imports:\n  " + "\n  ".join(offenders)
    )
