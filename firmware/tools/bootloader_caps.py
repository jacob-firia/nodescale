#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Read a Gecko bootloader image's capabilities, as the bootloader itself reports them.

The main bootloader's table (MainBootloaderTable_t in the SDK's
bootloader/api/btl_interface.h) starts with its magic, 0x5ECDB007, and the table
layout version 2, followed by the version, the size, the start and end of the
application space and the capabilities word. The bootloader sets each "enforce"
bit from the same configuration a secure build profile overrides, so reading the
word from the built image shows what the compiled bootloader enforces.

    bootloader_caps.py <image.bin>                      print the capability flags
    bootloader_caps.py <image.bin> --profile <name>     fail unless they match the profile
"""

from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

MAGIC_MAIN = 0x5ECDB007
LAYOUT_MAIN = 0x00000002

FLAGS = {
    "enforce-signed-upgrade": 1 << 0,
    "enforce-encrypted-upgrade": 1 << 1,
    "enforce-secure-boot": 1 << 2,
    "bootloader-upgrade": 1 << 4,
    "gbl": 1 << 5,
    "gbl-signature": 1 << 6,
    "gbl-encryption": 1 << 7,
    "enforce-certificate-secure-boot": 1 << 8,
    "rollback-protection": 1 << 9,
    "storage": 1 << 16,
    "communication": 1 << 20,
}

# The enforce bits each profile must show; every other enforce bit must be off.
ENFORCED = ("enforce-signed-upgrade", "enforce-encrypted-upgrade", "enforce-secure-boot",
            "enforce-certificate-secure-boot", "rollback-protection")
PROFILE_ON = {
    "dev": set(),
    "test-key": {"enforce-signed-upgrade", "enforce-secure-boot"},
    "production": {"enforce-signed-upgrade", "enforce-secure-boot"},
}


def capabilities(image: bytes) -> int:
    """The capabilities word of the one main bootloader table in the image."""
    head = struct.pack("<II", MAGIC_MAIN, LAYOUT_MAIN)
    found = []
    at = image.find(head)
    while at != -1:
        found.append(at)
        at = image.find(head, at + 1)
    if len(found) != 1:
        raise ValueError(f"expected one main bootloader table, found {len(found)}")
    # magic, layout, version, size, startOfAppSpace, endOfAppSpace, capabilities
    return struct.unpack_from("<7I", image, found[0])[6]


def names(caps: int) -> list[str]:
    return [n for n, bit in FLAGS.items() if caps & bit]


def main() -> int:
    ap = argparse.ArgumentParser(description="Read a Gecko bootloader image's capabilities.")
    ap.add_argument("image", type=Path)
    ap.add_argument("--profile", choices=sorted(PROFILE_ON))
    args = ap.parse_args()
    try:
        caps = capabilities(args.image.read_bytes())
    except (OSError, ValueError) as e:
        print(f"bootloader_caps: {args.image}: {e}", file=sys.stderr)
        return 1
    have = set(names(caps))
    print(f"bootloader_caps: {args.image.name}: 0x{caps:08x} {' '.join(sorted(have))}")
    if args.profile is None:
        return 0
    want = PROFILE_ON[args.profile]
    wrong = sorted((want - have) | ((have & set(ENFORCED)) - want))
    if wrong:
        print(f"bootloader_caps: {args.image.name} does not match the {args.profile} profile: "
              f"{', '.join(wrong)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
