# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Build the SDK as it would be published, and check what was built.

    python3 -I scripts/release/check_sdk_dist.py [--root DIR] --twine SPEC

Builds ``firmware/python/sdk`` with ``uv build``: the sdist, then the wheel from that sdist, as
an installer from source would. Fails, naming each problem, when:

- the build fails (an sdist that cannot make its own wheel, for one);
- ``twine check --strict`` (run pinned, ``uv tool run --from SPEC``) refuses either file;
- the sdist's PKG-INFO, the wheel's METADATA or the wheel's ``nodescale_sdk/__init__.py``
  states a version other than VERSION;
- the wheel lacks a file the SDK needs at run time: the generated ``_abi.py`` and the bundle
  tool with its codecs and limits under ``nodescale_sdk/_fw/``.

Nothing is uploaded. Standard library, uv and the pinned twine.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

SDK = "firmware/python/sdk"
#: What the wheel must carry for `nodescale app` to run from it alone.
WHEEL_NEEDS = (
    "nodescale_sdk/_abi.py",
    "nodescale_sdk/_fw/tools/bundle.py",
    "nodescale_sdk/_fw/tools/bundle_limits.py",
    "nodescale_sdk/_fw/tools/mpy_tables.py",
    "nodescale_sdk/_fw/tools/set_v1.py",
    "nodescale_sdk/_fw/tools/spec_v1.py",
    "nodescale_sdk/_fw/gen/nodescale_features/__init__.py",
)
META_VERSION = re.compile(r"^Version: (\S+)$", re.M)
INIT_VERSION = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.M)


def check_files(sdist: Path, wheel: Path, version: str) -> list[str]:
    """Problems with the built sdist and wheel, against VERSION."""
    problems: list[str] = []
    with tarfile.open(sdist) as t:
        info = next((m for m in t.getmembers() if m.name.count("/") == 1 and m.name.endswith("/PKG-INFO")), None)
        got = META_VERSION.search(t.extractfile(info).read().decode()) if info else None
    if not got or got.group(1) != version:
        problems.append(f"{sdist.name}: PKG-INFO says {got and got.group(1)}, and VERSION is {version}")
    with zipfile.ZipFile(wheel) as z:
        names = set(z.namelist())
        meta = next((n for n in names if n.endswith(".dist-info/METADATA")), None)
        got = META_VERSION.search(z.read(meta).decode()) if meta else None
        if not got or got.group(1) != version:
            problems.append(f"{wheel.name}: METADATA says {got and got.group(1)}, and VERSION is {version}")
        init = INIT_VERSION.search(z.read("nodescale_sdk/__init__.py").decode()) if "nodescale_sdk/__init__.py" in names else None
        if not init or init.group(1) != version:
            problems.append(f"{wheel.name}: nodescale_sdk/__init__.py says {init and init.group(1)}, and VERSION is {version}")
        problems += [f"{wheel.name}: carries no {n}" for n in WHEEL_NEEDS if n not in names]
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    ap.add_argument("--twine", required=True, help="the pinned twine, e.g. twine==7.0.0")
    args = ap.parse_args(argv)
    root = Path(args.root)
    version = (root / "VERSION").read_text().strip()
    with tempfile.TemporaryDirectory() as out:
        built = subprocess.run(["uv", "build", "--quiet", str(root / SDK), "-o", out], capture_output=True, text=True)
        if built.returncode != 0:
            print(f"uv build {SDK} failed:\n{built.stderr.strip()}")
            return 1
        sdists, wheels = sorted(Path(out).glob("*.tar.gz")), sorted(Path(out).glob("*.whl"))
        if len(sdists) != 1 or len(wheels) != 1:
            print(f"uv build {SDK} made {[p.name for p in sdists + wheels]}, not one sdist and one wheel")
            return 1
        twine = subprocess.run(["uv", "tool", "run", "--quiet", "--from", args.twine, "twine", "check", "--strict",
                                str(sdists[0]), str(wheels[0])], capture_output=True, text=True)
        problems = [] if twine.returncode == 0 else [f"twine check --strict:\n{twine.stdout}{twine.stderr}".rstrip()]
        problems += check_files(sdists[0], wheels[0], version)
        for p in problems:
            print(p)
        if not problems:
            print(f"check_sdk_dist: ok, {sdists[0].name} and {wheels[0].name} (built from the sdist) at {version}")
        return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
