# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Invariant 13: sparse-array delta is encapsulated in the codec.

The codec module (src/mesh/codec.py) is the single CBOR<->Python
boundary. Sparse-array delta wire forms are a
wire-optimization artifact; the codec resolves them to canonical-length
Python lists before any core code sees them.

This test pins that boundary: no module outside codec.py may import
the sparse-related symbols. Core code must not need to know that
sparse deltas exist on the wire.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


# Symbols the codec may use internally but no other module may import.
# Symbols the codec must not define at all are listed too, so a change that
# adds one is rejected.
_BANNED_IMPORTS = {
    # Currently-private codec helpers (forbidden to leak)
    "_is_sparse_delta_shape",
    "_resolve_array_size",
    "_resolve_sparse",
    "_resolve_init_value",
    # Deleted public helpers (forbidden to revive)
    "SparseArrayDelta",
    "apply_sparse_delta",
    "merge_property_dict",
    "resolve_sparse_deltas",
}

# The only production module allowed to know about the sparse wire form.
_ALLOWED_FILES = {
    "src/mesh/codec.py",
}


def _gateway_server_root() -> Path:
    """Path to the gateway-server package root (contains src/ and tests/)."""
    return Path(__file__).resolve().parents[3]


def _scan_production_files() -> list[Path]:
    """Scan src/ only — tests legitimately use whitebox imports of private helpers."""
    root = _gateway_server_root() / "src"
    return [p for p in root.rglob("*.py") if "__pycache__" not in str(p) and "/build/" not in str(p)]


def test_no_production_module_outside_codec_imports_sparse_symbols() -> None:
    """Static-import scan over src/: sparse-delta is codec-private."""
    root = _gateway_server_root()
    offenders: list[tuple[str, str]] = []

    for path in _scan_production_files():
        rel = path.relative_to(root).as_posix()
        if rel in _ALLOWED_FILES:
            continue

        text = path.read_text(encoding="utf-8")
        for symbol in _BANNED_IMPORTS:
            pattern = rf"from\s+\S+\s+import\s+[^\n]*\b{re.escape(symbol)}\b"
            if re.search(pattern, text, re.MULTILINE):
                offenders.append((rel, symbol))

    if offenders:
        msg = "Sparse-delta symbols leaked outside codec:\n"
        for rel, sym in offenders:
            msg += f"  {rel} imports {sym}\n"
        msg += (
            "\nFix: sparse-delta is a codec-private wire-format concern. "
            "Domain code should receive canonical Python lists from "
            "decode_inbound_partial and never see the sparse form."
        )
        pytest.fail(msg)


def test_codec_does_not_export_sparse_symbols_in_dunder_all() -> None:
    """Belt-and-suspenders: codec.py's __all__ (if present) excludes sparse symbols."""
    codec_path = _gateway_server_root() / "src/mesh/codec.py"
    text = codec_path.read_text(encoding="utf-8")
    match = re.search(r"__all__\s*=\s*\[(.*?)\]", text, re.DOTALL)
    if match is None:
        return  # no __all__ — nothing to check
    exported = match.group(1)
    for symbol in _BANNED_IMPORTS:
        assert symbol not in exported, (
            f"codec.py __all__ exports private symbol {symbol!r}; " f"sparse-delta must be encapsulated."
        )
