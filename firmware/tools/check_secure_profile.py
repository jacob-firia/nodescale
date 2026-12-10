#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Hold every node bootloader's security settings to its profile's table.

Each bootloader's generated config/btl_core_cfg.h sets the Gecko bootloader's
security options. A secure build profile (cmake/secure_profile.cmake) names
boot/btl_secure_cfg.h as the bootloader's BTL_CONFIG_FILE, which includes that
file and overrides the security options. A setting that quietly changes, in a
regenerate or by hand, would ship a "secure" bootloader that checks less than it
should. So this runs the C preprocessor on the header each profile compiles
(btl_core_cfg.h for dev, btl_secure_cfg.h over it for a secure profile), with
the definitions that profile adds, and compares the result with the table
below. It also fails on a node bootloader project that build.sh builds but the
table does not list, so a new bootloader cannot skip the check.

    check_secure_profile.py [--firmware-dir DIR]   check the tree
    check_secure_profile.py --project NAME...      check these bootloaders, which
                                                   must have been generated
    check_secure_profile.py --self-test            prove it fails when it should

btl_core_cfg.h is generated when a bootloader builds (tools/slc_generate.sh,
which runs this with --project on every bootloader it generates). Checking the
tree skips a bootloader not generated yet, and says so.

Needs a C compiler (`cc`, or $CC) on the host.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FIRMWARE = Path(__file__).resolve().parent.parent

# The header a secure profile names as BTL_CONFIG_FILE, relative to firmware/.
SECURE_HEADER = Path("boot") / "btl_secure_cfg.h"

# The definitions each profile adds (cmake/secure_profile.cmake).
PROFILE_DEFINES: dict[str, list[str]] = {
    "dev": [],
    "test-key": ["-DNODESCALE_SECURE_BUILD=1", "-DNODESCALE_SECURE_PROFILE=1"],
    "production": ["-DNODESCALE_SECURE_BUILD=1", "-DNODESCALE_SECURE_PROFILE=2"],
}

# The security settings every bootloader must have, per profile.
_DEV = {
    "BOOTLOADER_ENFORCE_SIGNED_UPGRADE": "0",
    "BOOTLOADER_ENFORCE_SECURE_BOOT": "0",
    "BOOTLOADER_WRITE_DISABLE": "0",
    "BOOTLOADER_SUPPORT_CERTIFICATES": "0",
    "BOOTLOADER_FALLBACK_LEGACY_KEY": "1",
    "BOOTLOADER_ENFORCE_ENCRYPTED_UPGRADE": "0",
    "BOOTLOADER_ROLLBACK_PROTECTION": "0",
    "APPLICATION_WRITE_DISABLE": "0",
}
_TEST_KEY = {
    **_DEV,
    "BOOTLOADER_ENFORCE_SIGNED_UPGRADE": "1",
    "BOOTLOADER_ENFORCE_SECURE_BOOT": "1",
    "BOOTLOADER_WRITE_DISABLE": "1",
}
_PRODUCTION = {**_TEST_KEY, "BOOTLOADER_FALLBACK_LEGACY_KEY": "0"}
PROFILES = {"dev": _DEV, "test-key": _TEST_KEY, "production": _PRODUCTION}

# Every node bootloader project, and the profiles it must satisfy.
TABLE: dict[str, dict[str, dict[str, str]]] = {
    "wp2_fg25_boot_app": PROFILES,
    "wp2_mg24_boot_app": PROFILES,
    "wp2_fg25_boot_rcp": PROFILES,
    "wp2_mg24_boot_rcp": PROFILES,
}


def project_folder(firmware: Path, name: str) -> Path:
    """A node bootloader's project folder: ports/wp2/<name>/, beside the firmware folder."""
    return firmware.parent / "ports" / "wp2" / name


def build_sh_bootloaders(firmware: Path) -> list[str]:
    """The node bootloader projects in build.sh's FRAMEWORK_PROJECT_NAMES."""
    text = (firmware / "build.sh").read_text()
    m = re.search(r"^FRAMEWORK_PROJECT_NAMES=\((.*?)\)", text, re.S | re.M)
    if not m:
        raise SystemExit("check_secure_profile: FRAMEWORK_PROJECT_NAMES not found in build.sh")
    return [n for n in m.group(1).split() if re.fullmatch(r"wp2_\w+_boot_\w+", n)]


def macros(header: Path, defines: list[str], includes: list[Path] = ()) -> dict[str, str]:
    cc = os.environ.get("CC", "cc")
    out = subprocess.run(
        [cc, "-E", "-dM", "-x", "c", *defines, *[f"-I{d}" for d in includes], str(header)],
        check=True, capture_output=True, text=True,
    ).stdout
    found: dict[str, str] = {}
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0] == "#define":
            found[parts[1]] = parts[2].strip()
    return found


def check(firmware: Path, projects: list[str] | None = None, skipped: list[str] | None = None) -> list[str]:
    """The table's errors. With `projects`, only those bootloaders' headers are
    checked and each must exist; without, a bootloader with no generated header
    is appended to `skipped` instead."""
    errors: list[str] = []
    for name in projects or []:
        if name not in TABLE:
            errors.append(f"{name}: not a WP2 bootloader in this check's table")
    for name in build_sh_bootloaders(firmware):
        if name not in TABLE:
            errors.append(f"{name}: a WP2 bootloader in build.sh with no row in this check's table")
    secure = firmware / SECURE_HEADER
    cmake = (firmware / "cmake" / "secure_profile.cmake").read_text()
    if f'BTL_CONFIG_FILE=\\"{SECURE_HEADER.name}\\"' not in cmake:
        errors.append(f"cmake/secure_profile.cmake does not name {SECURE_HEADER.name} as BTL_CONFIG_FILE")
    if not secure.is_file():
        errors.append(f"{secure} is missing")
    for name, profiles in TABLE.items():
        if projects is not None and name not in projects:
            continue
        config = project_folder(firmware, name) / "config"
        header = config / "btl_core_cfg.h"
        if not header.is_file():
            if projects is None and skipped is not None:
                skipped.append(name)
            else:
                errors.append(f"{name}: {header} is missing")
            continue
        for profile, want in profiles.items():
            if profile == "dev":
                got = macros(header, PROFILE_DEFINES[profile])
            elif secure.is_file():
                got = macros(secure, PROFILE_DEFINES[profile], [config])
            else:
                continue
            for macro, value in want.items():
                if got.get(macro) != value:
                    errors.append(
                        f"{name} ({profile}): {macro} is {got.get(macro, 'undefined')}, want {value}")
    return errors


# A generated btl_core_cfg.h's security settings, written as the generator writes them,
# for the self-test: the tree's own headers exist only once generated.
GENERATED_DEV = "#ifndef BTL_CORE_CONFIG_H\n#define BTL_CORE_CONFIG_H\n" + "".join(
    f"#define {name}                    {value}\n" for name, value in _DEV.items()) + "#endif\n"


def self_test() -> int:
    """Each planted fault must fail the check, and the clean copy must pass."""
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        def copy() -> Path:
            dst = Path(tempfile.mkdtemp(dir=tmp)) / "firmware"
            dst.mkdir()
            shutil.copy(FIRMWARE / "build.sh", dst / "build.sh")
            for rel in (SECURE_HEADER, Path("cmake") / "secure_profile.cmake"):
                (dst / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(FIRMWARE / rel, dst / rel)
            for name in TABLE:
                (project_folder(dst, name) / "config").mkdir(parents=True)
                (project_folder(dst, name) / "config" / "btl_core_cfg.h").write_text(GENERATED_DEV)
            return dst

        clean = copy()
        if check(clean):
            print("self-test: FAIL a clean copy does not pass", file=sys.stderr)
            failures += 1

        flipped = copy()
        cfg = flipped / SECURE_HEADER
        text = cfg.read_text()
        planted = re.sub(r"(#define BOOTLOADER_FALLBACK_LEGACY_KEY\s+)0", r"\g<1>1", text, count=1)
        assert planted != text, "self-test: the production fallback line was not found"
        cfg.write_text(planted)
        if not any("production" in e and "FALLBACK" in e for e in check(flipped)):
            print("self-test: FAIL a flipped production define passes", file=sys.stderr)
            failures += 1

        dev_flip = copy()
        cfg = project_folder(dev_flip, "wp2_fg25_boot_app") / "config" / "btl_core_cfg.h"
        cfg.write_text(cfg.read_text().replace(
            "#define BOOTLOADER_ENFORCE_SIGNED_UPGRADE                    0",
            "#define BOOTLOADER_ENFORCE_SIGNED_UPGRADE                    1", 1))
        if not any("(dev)" in e for e in check(dev_flip)):
            print("self-test: FAIL a flipped dev define passes", file=sys.stderr)
            failures += 1

        unnamed = copy()
        cm = unnamed / "cmake" / "secure_profile.cmake"
        cm.write_text(cm.read_text().replace("BTL_CONFIG_FILE=", "BTL_CONFIG_UNUSED=", 1))
        if not any("BTL_CONFIG_FILE" in e for e in check(unnamed)):
            print("self-test: FAIL a secure profile that never names the header passes", file=sys.stderr)
            failures += 1

        regen = copy()
        cfg = project_folder(regen, "wp2_fg25_boot_rcp") / "config" / "btl_core_cfg.h"
        cfg.write_text(cfg.read_text().replace(
            "#define BOOTLOADER_ENFORCE_ENCRYPTED_UPGRADE", "#define BOOTLOADER_ENFORCE_ENCRYPTED_UPGRADE 1 //", 1))
        if not any("test-key" in e and "ENCRYPTED" in e for e in check(regen)):
            print("self-test: FAIL a generated setting the secure header does not override passes", file=sys.stderr)
            failures += 1

        extra = copy()
        sh = extra / "build.sh"
        sh.write_text(sh.read_text().replace(
            "FRAMEWORK_PROJECT_NAMES=(", "FRAMEWORK_PROJECT_NAMES=(wp2_fg26_boot_app ", 1))
        if not any("wp2_fg26_boot_app" in e for e in check(extra)):
            print("self-test: FAIL a bootloader missing from the table passes", file=sys.stderr)
            failures += 1

    print("check_secure_profile self-test: " + ("FAIL" if failures else "ok (6 cases)"))
    return 1 if failures else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Hold every WP2 bootloader to its secure profile table.")
    ap.add_argument("--firmware-dir", type=Path, default=FIRMWARE)
    ap.add_argument("--project", action="append", metavar="NAME",
                    help="check this generated bootloader only (repeatable)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    skipped: list[str] = []
    errors = check(args.firmware_dir, args.project, skipped)
    for e in errors:
        print(f"check_secure_profile: {e}", file=sys.stderr)
    if errors:
        return 1
    checked = len(args.project) if args.project else len(TABLE) - len(skipped)
    print(f"check_secure_profile: ok ({checked} bootloaders x {len(PROFILES)} profiles"
          + (f"; not generated yet, so checked when they build: {', '.join(skipped)}" if skipped else "") + ")")
    return 0


if __name__ == "__main__":
    sys.exit(main())
