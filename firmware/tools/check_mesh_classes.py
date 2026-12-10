#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fail on a console command the firmware registers but shared/mesh_commands.py does not class.

A secure build answers over the mesh only the lines mesh_commands.py classes
mesh-read, so a new command is refused there until it is classed. This check
makes that a decision rather than an accident: every literal
`cli_register("<name>", ...)` in the firmware's C sources, and in the boards'
and meshes' beside it in ports/, must name a command that appears in the
table, as mesh-read or usb-only. Commands an application
registers at run time (nodescale.cli.register) are not in the C sources; a secure
build refuses them over the mesh as unlisted.

    check_mesh_classes.py [--firmware-dir DIR]   check the tree
    check_mesh_classes.py --self-test            prove it fails on an unclassed command
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import shutil
import sys
import tempfile
from pathlib import Path

FIRMWARE = Path(__file__).resolve().parent.parent
SHARED = FIRMWARE.parent / "shared"
SKIP = {"micropython", "build", "tests", "autogen"}
# A project's SDK folder carries its version (simplicity_sdk_<version>/).
SKIP_PREFIXES = ("simplicity_sdk_",)
REGISTER = re.compile(r'\bcli_register\s*\(\s*"([^"]*)"')


def table_names() -> set[str]:
    spec = importlib.util.spec_from_file_location("mesh_commands", SHARED / "mesh_commands.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.names()


def registered(firmware: Path) -> list[tuple[str, Path]]:
    """Every literal registration under the firmware folder and ports/ beside it."""
    found = []
    for root in (firmware, firmware.parent / "ports"):
        for path in sorted(root.rglob("*.c")):
            parts = path.relative_to(root).parts
            if SKIP & set(parts) or any(p.startswith(SKIP_PREFIXES) for p in parts):
                continue
            for name in REGISTER.findall(path.read_text(errors="replace")):
                found.append((name, path))
    return found


def check(firmware: Path) -> list[str]:
    names = table_names()
    return [f"{path.relative_to(firmware.parent)}: '{name}' has no mesh class in shared/mesh_commands.py"
            for name, path in registered(firmware) if name not in names]


def self_test() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        fw = Path(tmp) / "firmware"
        (fw / "node").mkdir(parents=True)
        shutil.copy(FIRMWARE / "node" / "sys_core.c", fw / "node" / "sys_core.c")
        clean = check(fw)
        board = Path(tmp) / "ports" / "wp2" / "wp2_fg25_app"
        board.mkdir(parents=True)
        (board / "planted.c").write_text(
            'void planted_init(void) { cli_register("wipe", cmd_wipe, "erase everything"); }\n')
        planted = check(fw)
    ok = not clean and len(planted) == 1 and "'wipe'" in planted[0]
    print("check_mesh_classes self-test: " + ("ok" if ok else f"FAIL {clean} {planted}"))
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Every registered console command has a mesh class.")
    ap.add_argument("--firmware-dir", type=Path, default=FIRMWARE)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    errors = check(args.firmware_dir)
    for e in errors:
        print(f"check_mesh_classes: {e}", file=sys.stderr)
    if errors:
        return 1
    print(f"check_mesh_classes: ok ({len(registered(args.firmware_dir))} registered commands, all classed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
