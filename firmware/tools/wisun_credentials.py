#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Compile an owner's Wi-SUN credentials into a secure main-SoC image.

    python3 tools/wisun_credentials.py generate <folder> --out <file.c>

<folder> holds the owner's chain as PEM files:

    ca.pem       the CA the node trusts (the border router's certificates chain to it)
    device.pem   the node's device certificate, issued under that CA
    device.key   the node's private key ("PRIVATE KEY" or "EC PRIVATE KEY")

The output defines wisun_owner_ca_certificate, wisun_owner_device_certificate
and wisun_owner_device_private_key as NUL-terminated PEM text, which
ports/wisun/node/wisun_creds.h names in a secure build. cmake/secure_profile.cmake
runs this at configure for every secure Wi-SUN project, from the folder
NODESCALE_WISUN_CREDENTIALS names.

It refuses, and the configure fails:
  - a folder missing any of the three files;
  - a file that is not exactly one PEM block of the right kind;
  - a file longer than the 2047 characters the node reads (net_wisun.c);
  - any certificate or key of the SDK's demonstration chain that each
    Wi-SUN project's configuration (config/wisun/wisun_settings.wisunconf)
    carries, and the port's build generates into its sl_wisun_config.c. That chain is
    public, so a node built with it is admitted by any border router set up
    with it, and a secure image never holds it.

demo_blocks() is that chain, which tools/check_no_default_creds.py also scans
every secure image for. It comes from the SDK: the build writes each project's
configuration from an SDK template (the project's slc_inputs.toml names it,
tools/slc_inputs.py), and the chain is read from those configurations once a
build has written them, and from the templates in the SDK that SISDK_DIR or a
project's simplicity_sdk link names. With neither, it fails: a secure build
always generates its project first, so it always finds the chain.

NODESCALE_WISUN_DEMO_CHAIN may name one more file, of PEM blocks, whose blocks
are refused as well: a test with no SDK (tools/secure_build.test.sh, the
self-tests) gives a stand-in chain there. It only adds to the chain, never
takes the place of what the build and the SDK hold.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import glob
import re
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
FIRMWARE = os.path.normpath(os.path.join(HERE, ".."))

# The Wi-SUN projects, whose configurations carry the demonstration chain: JSON,
# whose PEM strings the generator copies into the generated sl_wisun_config.c.
WISUN_PROJECTS = ("../ports/wp2/wp2_fg25_app", "../ports/dk_fg25/dk_fg25_app")
WISUN_CONFIG = "config/wisun/wisun_settings.wisunconf"

# What the node reads: cert_strlen(..., 2048) + 1 in net_wisun.c.
MAX_PEM = 2047

FILES = (
    ("ca.pem", "wisun_owner_ca_certificate", ("CERTIFICATE",)),
    ("device.pem", "wisun_owner_device_certificate", ("CERTIFICATE",)),
    ("device.key", "wisun_owner_device_private_key", ("PRIVATE KEY", "EC PRIVATE KEY")),
)

_BLOCK = re.compile(r"-----BEGIN ([A-Z ]+)-----(.*?)-----END \1-----", re.S)


class CredentialError(Exception):
    pass


def pem_blocks(text: str) -> list[tuple[str, bytes]]:
    """Every PEM block in text, as (label, DER bytes)."""
    out = []
    for m in _BLOCK.finditer(text):
        body = re.sub(r"\s+", "", m.group(2))
        try:
            out.append((m.group(1), base64.b64decode(body, validate=True)))
        except ValueError as e:
            raise CredentialError(f"a {m.group(1)} block is not base64: {e}") from e
    return out


def demo_configs(firmware: str = FIRMWARE, sdk: str | None = None) -> list[str]:
    """Where the demonstration chain may be read: each Wi-SUN project's configuration, and the
    SDK template it is written from, in the SDK `sdk`, SISDK_DIR or the project's link names."""
    paths = []
    stand_in = os.environ.get("NODESCALE_WISUN_DEMO_CHAIN")
    if stand_in:
        paths.append(stand_in)
    for rel in WISUN_PROJECTS:
        project = os.path.join(firmware, rel)
        paths.append(os.path.join(project, WISUN_CONFIG))
        try:
            with open(os.path.join(project, "slc_inputs.toml"), "rb") as f:
                entries = tomllib.load(f).get("file", [])
        except OSError:
            entries = []
        sdks = [d for d in (sdk, os.environ.get("SISDK_DIR")) if d]
        sdks += sorted(glob.glob(os.path.join(project, "simplicity_sdk_*")))
        for entry in entries:
            if entry.get("out") == WISUN_CONFIG:
                paths += [os.path.join(d, entry["sdk"]) for d in sdks]
    return paths


def demo_blocks(firmware: str = FIRMWARE, sdk: str | None = None) -> list[tuple[str, bytes]]:
    """The demonstration chain's blocks, from every configuration demo_configs() finds, without repeats."""
    seen: list[tuple[str, bytes]] = []
    for path in demo_configs(firmware, sdk):
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as f:
            text = f.read()
        if path.endswith(".wisunconf"):
            text = "\n".join(v for v in json.loads(text).values() if isinstance(v, str))
        for block in pem_blocks(text):
            if block not in seen:
                seen.append(block)
    if not seen:
        raise CredentialError(
            "no Wi-SUN demonstration chain to check against: build a Wi-SUN project first "
            "(its configuration is written from the SDK), or set SISDK_DIR to the SDK "
            "(a test with no SDK names a stand-in chain in NODESCALE_WISUN_DEMO_CHAIN)")
    return seen


def read_credentials(folder: str, demo: list[tuple[str, bytes]]) -> list[tuple[str, str]]:
    """(C symbol, PEM text) for each file, or CredentialError naming what is wrong."""
    if not os.path.isdir(folder):
        raise CredentialError(f"{folder} is not a folder")
    demo_ders = {der for _, der in demo}
    out = []
    for name, symbol, labels in FILES:
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            raise CredentialError(f"{path} is missing")
        with open(path, encoding="ascii", errors="replace") as f:
            text = f.read().strip()
        blocks = pem_blocks(text)
        if len(blocks) != 1 or blocks[0][0] not in labels:
            want = " or ".join(labels)
            raise CredentialError(f"{path} must hold exactly one {want} PEM block")
        if blocks[0][1] in demo_ders:
            raise CredentialError(
                f"{path} is the Silicon Labs demonstration chain, which is public: "
                "a secure image needs the owner's own credentials"
            )
        pem = "\r\n".join(line.strip() for line in text.splitlines() if line.strip())
        if len(pem) > MAX_PEM:
            raise CredentialError(f"{path} is {len(pem)} characters; the node reads {MAX_PEM} at most")
        out.append((symbol, pem))
    return out


def render(creds: list[tuple[str, str]]) -> str:
    lines = [
        "/* Generated by tools/wisun_credentials.py: the owner's Wi-SUN credentials. */",
        "#include <stdint.h>",
        "",
    ]
    for symbol, pem in creds:
        parts = pem.split("\r\n")
        lines.append(f"const uint8_t {symbol}[] =")
        for i, part in enumerate(parts):
            end = ";" if i == len(parts) - 1 else ""
            crlf = "" if i == len(parts) - 1 else "\\r\\n"
            lines.append(f'    "{part}{crlf}"{end}')
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    gen = sub.add_parser("generate", help="write the C file for a credentials folder")
    gen.add_argument("folder")
    gen.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        creds = read_credentials(args.folder, demo_blocks())
    except CredentialError as e:
        print(f"wisun_credentials: {e}", file=sys.stderr)
        return 1
    text = render(creds)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="ascii") as f:
        f.write(text)
    print(f"wisun_credentials: {args.out} from {args.folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
