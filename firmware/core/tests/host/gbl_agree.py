#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The core's GBL check and python/tools/gbl.py agree on every vector and on variants of them.

    gbl_agree.py <test_gbl_verify binary> <vectors dir> <work dir>

Each GBL vector, and variants made from the signed ones (single bytes changed across the
file, truncations, 0xFF padding added, other bytes added), is written to the work dir and
judged by both: the C check through `test_gbl_verify --verdict`, and gbl.py's verify()
without the secure-boot check (the core inside a GBL is the coprocessor bootloader's
to check, not the main SoC's). They must agree on accepting or refusing every file. The reasons
may be worded differently; gbl.py checks the CRC before the signature, the core in the
order it reads the file.
"""

from __future__ import annotations

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "python", "tools"))

import gbl  # noqa: E402


def variants(name: str, data: bytes) -> dict[str, bytes]:
    out = {name: data}
    if not name.startswith(("signed", "core-")):
        return out
    stem = name.removesuffix(".gbl")
    for at in range(0, len(data), 5):
        changed = bytearray(data)
        changed[at] ^= 0x01
        out[f"{stem}-flip{at}.gbl"] = bytes(changed)
    for cut in sorted({0, 7, 8, 15, 16, len(data) // 2, len(data) - 13, len(data) - 12, len(data) - 1}):
        if 0 <= cut < len(data):
            out[f"{stem}-cut{cut}.gbl"] = data[:cut]
    out[f"{stem}-pad.gbl"] = data + b"\xff" * 700
    out[f"{stem}-junk.gbl"] = data + b"\xff\x00"
    return out


def python_verdict(data: bytes, key) -> bool:
    try:
        gbl.verify(data, key, secure_boot=False)
    except gbl.GblError:
        return False
    return True


def main() -> int:
    binary, vectors, work = sys.argv[1:4]
    os.makedirs(work, exist_ok=True)
    pub = os.path.join(vectors, "test-key.pub.pem")
    with open(pub, "rb") as f:
        key = gbl.load_public_key(f.read())

    files: dict[str, bool] = {}
    for name in sorted(os.listdir(vectors)):
        if not name.endswith(".gbl"):
            continue
        with open(os.path.join(vectors, name), "rb") as f:
            data = f.read()
        for vname, vdata in variants(name, data).items():
            path = os.path.join(work, vname)
            with open(path, "wb") as f:
                f.write(vdata)
            files[path] = python_verdict(vdata, key)

    out = subprocess.run([binary, "--verdict", pub, *files], capture_output=True, text=True, check=True).stdout
    c_verdicts = dict(line.rsplit(" ", 1) for line in out.splitlines())
    problems = [
        f"{os.path.basename(p)}: gbl.py {'accepts' if ok else 'refuses'}, the core says {c_verdicts.get(p)}"
        for p, ok in files.items()
        if (c_verdicts.get(p) == "ok") != ok
    ]
    if problems:
        print("gbl_agree: the core and gbl.py disagree:\n  " + "\n  ".join(problems))
        return 1
    accepted = sum(files.values())
    print(f"gbl_agree: ok, the core and gbl.py agree on {len(files)} GBLs ({accepted} accepted)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
