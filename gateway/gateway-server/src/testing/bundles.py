# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Build application bundles (.fpk) for tests.

The same layout as ``firmware/python/tools/bundle.py``'s ``build`` (and
``firmware/core/ota/bundle.h``): "FPK1", the header length (32-bit
little-endian), the CBOR header, the files' bodies, and a SHA-256 over all of
it. cbor2 writes the header; for the subset a header uses (text, unsigned
integers, lists, a map) its encoding is the tool's.
"""

from __future__ import annotations

import hashlib
import struct
from typing import Any

import cbor2

MAIN_PY = b"import nodescale\nnodescale.sys.ready()\n"


def make_bundle(
    app: str = "envsensor",
    version: str = "0.3.0",
    *,
    files: dict[str, bytes] | None = None,
    api: int = 1,
    header_extra: dict[str, Any] | None = None,
) -> bytes:
    """A valid bundle, unless *header_extra* overrides a key into a bad one."""
    bodies = files if files is not None else {"main.py": MAIN_PY, "lib/sensor.py": b"VALUE = 1\n"}
    header: dict[str, Any] = {"app": app, "version": version, "api": api}
    header["files"] = [[path, len(data)] for path, data in bodies.items()]
    if header_extra:
        header.update(header_extra)
    raw = cbor2.dumps(header)
    blob = b"FPK1" + struct.pack("<I", len(raw)) + raw + b"".join(bodies.values())
    return blob + hashlib.sha256(blob).digest()
