# SPDX-License-Identifier: Apache-2.0
# Copyright Firia, Inc. and NodeScale contributors
"""Keep Silicon Labs' files out of the repository.

    python3 -I scripts/release/check_silabs_files.py [--root DIR]

Silicon Labs' SDK, and everything `slc generate` writes from it, is under the Silicon Labs
Master Software License Agreement (MSLA), which is not an open-source licence and does not
let its source be published. The firmware build fetches the SDK and generates each project's
output itself (firmware/tools/slc_generate.sh), so none of it is ever committed. A tracked file
fails when:

- its header carries the MSLA notice: its text names Silicon Laboratories as "the licensor of
  this software" and the "Master Software License Agreement" (mentions of the licence
  elsewhere, such as this docstring, are not notices);
- it is slc output in a firmware project (any folder <project>/ holding <project>.slcp, such
  as ports/<board>/<project>/): anything in autogen/ or linker_options/, anything in config/
  but a GATT database the project writes (*.btconf), a <project>.slpb, or anything in
  <project>_cmake/ but its CMakeLists.txt and CMakePresets.json. The SDK's Wi-SUN, radio and
  radio-priority configurator files are slc's or the build's too: a project lists what it
  changes in them in its slc_inputs.toml (firmware/tools/slc_inputs.py);
- it is, or is inside, a simplicity_sdk_* folder or link.

Fix a failure by removing the file from git (the build makes it), by moving a setting into the
project's .slcp or slc_inputs.toml, or by replacing the file with code under the repository's
own licence.

labels() is a second check, run here too: a file the tree marks with a Silicon Labs licence
(a LicenseRef-SiliconLabs-* identifier, in its SPDX header, in a REUSE.toml annotation that
names it, or as a licence text under LICENSES/). Such a mark says the file is Silicon Labs'
and kept anyway; nothing of Silicon Labs' is kept, so the mark is always wrong: remove the
file or, if it is ours, give it this repository's licence.

Exit 0 when clean, 1 with one line per file.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
LICENSOR = re.compile(r"licensor\s+of\s+this\s+software\s+is\s+Silicon\s+Laboratories", re.I)
MSLA = re.compile(r"Master\s+Software\s+License\s+Agreement", re.I)
COMMENT = re.compile(r"(^|\n)\s*(\*|//|#)+", re.M)
# A project is a folder holding a .slcp of its own name, wherever it is in the tree.
PROJECT = re.compile(r"^((?:[^/]+/)*([^/]+))/\2\.slcp$")
INPUTS = (".btconf",)
SDK = re.compile(r"(^|/)simplicity_sdk_[^/]*(/|$)")


def has_notice(text: str) -> bool:
    flat = COMMENT.sub(" ", text[:20000])
    return bool(LICENSOR.search(flat) and MSLA.search(flat))


def tracked(root: Path) -> list[str]:
    # A hook runs with GIT_DIR set (always, in a linked worktree); git then takes the current
    # folder as the top of the tree and lists every file of the repository. Drop git's
    # variables so ls-files finds the repository from `root` itself.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    out = subprocess.run(["git", "ls-files", "-z"], cwd=root, env=env, capture_output=True, check=True).stdout
    return [p for p in out.decode().split("\0") if p]


def slc_output(rel: str, projects: dict[str, str]) -> bool:
    """Whether `rel` is a file slc writes into one of `projects` ({folder: name})."""
    for folder, name in projects.items():
        if not rel.startswith(folder + "/"):
            continue
        inner = rel[len(folder) + 1:]
        if inner.startswith(("autogen/", "linker_options/")):
            return True
        if inner.startswith("config/"):
            return not inner.endswith(INPUTS)
        if inner == f"{name}.slpb":
            return True
        if inner.startswith(f"{name}_cmake/"):
            return inner[len(name) + 7:] not in ("CMakeLists.txt", "CMakePresets.json")
        return False
    return False


def check(root: Path) -> list[tuple[str, str]]:
    """Every failing tracked file under `root`, with the rule it breaks."""
    files = tracked(root)
    projects = {m.group(1): m.group(2) for m in map(PROJECT.match, files) if m}
    bad: list[tuple[str, str]] = []
    for rel in files:
        if SDK.search(rel):
            bad.append((rel, "is in a simplicity_sdk_* folder or link; the build fetches the SDK"))
            continue
        if slc_output(rel, projects):
            bad.append((rel, "is slc output; the build generates it"))
            continue
        p = root / rel
        if p.is_symlink() or not p.is_file():
            continue
        try:
            text = p.read_text(errors="ignore")
        except OSError:
            continue
        if "Master" in text and has_notice(text):
            bad.append((rel, "carries the Silicon Labs MSLA notice"))
    return bad


# A Silicon Labs licence identifier, as REUSE reads one: LicenseRef-SiliconLabs-<anything>.
SILABS_REF = re.compile(r"LicenseRef-SiliconLabs\b[-\w.]*")
# An SPDX licence line at the start of a line, after any comment marks (the tag is split here
# so that REUSE does not read this line as this file's own).
SPDX_LINE = re.compile(r"^\W*SPDX-" + r"License-Identifier:(.*)$", re.M)


def reuse_glob(pattern: str) -> re.Pattern[str]:
    """A REUSE.toml path pattern as a regex: `**` crosses folders, `*` does not."""
    parts = re.split(r"(\*\*|\*)", pattern)
    rx = "".join(".*" if p == "**" else "[^/]*" if p == "*" else re.escape(p) for p in parts)
    return re.compile(rx + r"\Z")


def labels(root: Path) -> list[tuple[str, str]]:
    """Every tracked file under `root` marked with a Silicon Labs licence, with where the mark is."""
    files = tracked(root)
    bad: list[tuple[str, str]] = []
    for rel in files:
        if rel.startswith("LICENSES/") and SILABS_REF.search(rel):
            bad.append((rel, "is a Silicon Labs licence text; nothing kept here is under one"))
    reuse_toml = root / "REUSE.toml"
    if "REUSE.toml" in files and reuse_toml.is_file():
        for a in tomllib.loads(reuse_toml.read_text()).get("annotations", []):
            ref = SILABS_REF.search(str(a.get("SPDX-License-Identifier", "")))
            if not ref:
                continue
            paths = a.get("path", [])
            globs = [reuse_glob(p) for p in ([paths] if isinstance(paths, str) else paths)]
            named = [rel for rel in files if any(g.match(rel) for g in globs)]
            for rel in named:
                bad.append((rel, f"is labelled {ref.group(0)} by REUSE.toml"))
            if not named:
                bad.append(("REUSE.toml", f"labels {paths} {ref.group(0)}"))
    for rel in files:
        p = root / rel
        if rel == "REUSE.toml" or p.is_symlink() or not p.is_file():
            continue
        try:
            text = p.read_text(errors="ignore")
        except OSError:
            continue
        if "SiliconLabs" not in text:
            continue
        for m in SPDX_LINE.finditer(text):
            ref = SILABS_REF.search(m.group(1))
            if ref:
                bad.append((rel, f"is labelled {ref.group(0)} by its SPDX header"))
                break
    return bad


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Keep Silicon Labs' files out of the repository.")
    ap.add_argument("--root", type=Path, default=HERE.parents[1])
    args = ap.parse_args(argv)
    bad = check(args.root.resolve()) + labels(args.root.resolve())
    for rel, why in bad:
        print(f"FAIL {rel} {why}")
    if not bad:
        print("check_silabs_files: ok, no Silicon Labs file is tracked")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
