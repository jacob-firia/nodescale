# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Check that NodeScale has one version, and that what it publishes says so.

    python3 -I scripts/release/check_versions.py [--root DIR]

Reads VERSION, release.toml and towncrier.toml at the root (default: this repository) and
fails, naming each file, when:

- a published Python project's pyproject.toml version differs from VERSION;
- a file in release.toml's version_files has a `__version__` that differs from VERSION;
- a pyproject.toml is in none of release.toml's lists (publish, never, vendored), or a listed
  project has no pyproject.toml;
- a package.json does not set "private": true;
- a file in changelog.d/ is not README.md and is not a fragment named `+<slug>.<type>.md`
  (or `<number>.<type>.md`) with a type towncrier.toml defines.

Exit 0 when the tree is consistent, 1 with one line per problem otherwise. Standard library
only, so it runs before anything is installed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path

SKIP_DIRS = {"node_modules", ".venv", "venv", ".git", "dist", "build", "__pycache__", ".turbo"}
VERSION_LINE = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.M)


def walk(root: Path, name: str) -> list[Path]:
    found = []
    stack = [root]
    while stack:
        d = stack.pop()
        for p in d.iterdir():
            if p.is_symlink():
                continue
            if p.is_dir():
                if p.name not in SKIP_DIRS:
                    stack.append(p)
            elif p.name == name:
                found.append(p)
    return sorted(found)


def check(root: Path) -> list[str]:
    problems: list[str] = []
    version = (root / "VERSION").read_text().strip()
    release = tomllib.loads((root / "release.toml").read_text())
    py = release.get("python", {})
    lists = {k: [str(x).rstrip("/") for x in py.get(k, [])] for k in ("publish", "never", "vendored")}

    listed = {p for v in lists.values() for p in v}
    for kind, dirs in lists.items():
        for d in dirs:
            if not (root / d / "pyproject.toml").is_file():
                problems.append(f"release.toml lists {d} under {kind}, and {d}/pyproject.toml does not exist")
    for pp in walk(root, "pyproject.toml"):
        rel = pp.parent.relative_to(root).as_posix() or "."
        if rel not in listed:
            problems.append(
                f"{rel}/pyproject.toml is not listed in release.toml; add it to publish, never or vendored"
            )

    for d in lists["publish"]:
        pp = root / d / "pyproject.toml"
        if not pp.is_file():
            continue
        got = tomllib.loads(pp.read_text()).get("project", {}).get("version")
        if got != version:
            problems.append(f"{d}/pyproject.toml has version {got}, and VERSION is {version}")

    for f in py.get("version_files", []):
        p = root / f
        m = VERSION_LINE.search(p.read_text()) if p.is_file() else None
        got = m.group(1) if m else None
        if got != version:
            problems.append(f"{f} has __version__ {got}, and VERSION is {version}")

    if release.get("npm", {}).get("all_private", True):
        for pj in walk(root, "package.json"):
            try:
                private = json.loads(pj.read_text()).get("private") is True
            except json.JSONDecodeError:
                private = False
            if not private:
                problems.append(f'{pj.relative_to(root).as_posix()} does not set "private": true')

    towncrier = tomllib.loads((root / "towncrier.toml").read_text())["tool"]["towncrier"]
    types = [t["directory"] for t in towncrier.get("type", [])]
    fragments = root / towncrier.get("directory", "changelog.d")
    name = re.compile(r"^(\+[a-z0-9][a-z0-9-]*|\d+)\.(" + "|".join(map(re.escape, types)) + r")(\.\d+)?\.md$")
    if fragments.is_dir():
        for f in sorted(fragments.iterdir()):
            if f.name in ("README.md", ".gitignore", ".gitkeep"):
                continue
            if not name.match(f.name):
                problems.append(
                    f"{fragments.name}/{f.name} is not a fragment: name it +<slug>.<type>.md with a type of "
                    + ", ".join(types)
                )
    return problems


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Check that NodeScale has one version.")
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    args = ap.parse_args(argv)
    try:
        problems = check(args.root.resolve())
    except FileNotFoundError as e:
        print(f"FAIL {e.filename} is missing; run from a tree with VERSION, release.toml and towncrier.toml")
        return 2
    for p in problems:
        print(f"FAIL {p}")
    if not problems:
        print(f"check_versions: ok, everything published is at {(args.root / 'VERSION').read_text().strip()}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
