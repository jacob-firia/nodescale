# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Scan NodeScale for secrets with gitleaks, allowing only the documented dev defaults.

    python3 -I scripts/release/check_secrets.py [--root DIR] [--parity-only] [--commits REVS]

1. gitleaks must be 8.19 or later (`gitleaks dir` arrived in 8.19).
2. .gitleaks.toml's two dev-default allowlists must match scripts/release/
   dev-default-secrets.toml, where each entry has its reason: "documented dev defaults"
   holds the paths of the entries that cover a whole file, and "documented dev-default
   lines" the `line` of each entry that covers one line (a phrase on that line, written as
   is; gitleaks lets through any finding on a line holding it). With no such entry the
   lines allowlist is left out, since gitleaks refuses an allowlist with nothing in it.
3. `gitleaks dir` over the tree, with .gitleaks.toml and the fingerprints in .gitleaksignore,
   must find nothing. Findings are printed redacted. In a git checkout the tree scanned is the
   committed one (`git archive HEAD`), because gitleaks does not skip ignored files such as
   node_modules/; elsewhere it is the folder as it is.

With --commits, step 3 scans the changes those commits make under the root instead of the
tree (`gitleaks git` with REVS as its git log range, for example `origin/main..HEAD` or
`<sha> --not --remotes`). That takes about a second, so scripts/hooks/pre-push uses it for
the commits being pushed; a release and CI scan the whole tree.

Exit 0 when clean; 1 with the problems otherwise; 2 when gitleaks is missing or too old.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
MIN_VERSION = (8, 19, 0)
DEV_DEFAULTS = "documented dev defaults"
DEV_DEFAULT_LINES = "documented dev-default lines"


def _allowlist(gitleaks_toml: Path, name: str, required: bool = True) -> dict:
    cfg = tomllib.loads(gitleaks_toml.read_text())
    lists = [a for a in cfg.get("allowlists", []) if a.get("description", "").split(" (")[0] == name]
    if not lists and not required:
        return {}
    if len(lists) != 1:
        raise ValueError(f'{gitleaks_toml.name} needs exactly one allowlist described "{name}"')
    return lists[0]


def allowlisted_lines(gitleaks_toml: Path) -> set[str]:
    out = set()
    for rx in _allowlist(gitleaks_toml, DEV_DEFAULT_LINES, required=False).get("regexes", []):
        plain = re.sub(r"\\(.)", r"\1", rx)
        if re.escape(plain).replace("\\ ", " ") != rx:  # re.escape also escapes spaces
            raise ValueError(f"{gitleaks_toml.name}: dev-default line {rx!r} is not an escaped phrase")
        out.add(plain)
    return out


def allowlisted_paths(gitleaks_toml: Path) -> set[str]:
    out = set()
    for rx in _allowlist(gitleaks_toml, DEV_DEFAULTS).get("paths", []):
        m = re.fullmatch(r"\(\^\|/\)(.*)\$", rx)
        if not m:
            raise ValueError(f"{gitleaks_toml.name}: allowlist path {rx!r} is not of the form '(^|/)<path>$'")
        out.add(re.sub(r"\\(.)", r"\1", m.group(1)))
    return out


def _entries(dev_defaults_toml: Path) -> list[dict]:
    entries = tomllib.loads(dev_defaults_toml.read_text()).get("secret", [])
    for e in entries:
        if not str(e.get("reason", "")).strip():
            raise ValueError(f"{dev_defaults_toml.name}: {e.get('path')} has no reason")
    return entries


def documented_paths(dev_defaults_toml: Path) -> set[str]:
    return {e["path"] for e in _entries(dev_defaults_toml) if "line" not in e}


def documented_lines(dev_defaults_toml: Path) -> set[str]:
    return {e["line"] for e in _entries(dev_defaults_toml) if "line" in e}


def parity(root: Path) -> list[str]:
    toml, dd = root / ".gitleaks.toml", HERE / "dev-default-secrets.toml"
    problems = []
    for kind, allowed, documented in (
        ("path", allowlisted_paths(toml), documented_paths(dd)),
        ("line", allowlisted_lines(toml), documented_lines(dd)),
    ):
        problems += [f"{kind} {p!r} is allowlisted in .gitleaks.toml but not in dev-default-secrets.toml"
                     for p in sorted(allowed - documented)]
        problems += [f"{kind} {p!r} is in dev-default-secrets.toml but not allowlisted in .gitleaks.toml"
                     for p in sorted(documented - allowed)]
    return problems


def committed_tree(root: Path, into: Path) -> Path | None:
    """Extract HEAD's tree of `root` into `into`; None when `root` is not in a git checkout."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    inside = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=root, env=env, capture_output=True, text=True)
    if inside.stdout.strip() != "true":
        return None
    (into / "tree").mkdir()
    archive = subprocess.Popen(["git", "archive", "HEAD"], cwd=root, env=env, stdout=subprocess.PIPE)
    subprocess.run(["tar", "-x", "-C", str(into / "tree")], stdin=archive.stdout, check=True)
    if archive.wait() != 0:
        raise RuntimeError("git archive HEAD failed")
    return into / "tree"


def gitleaks_version() -> tuple[int, ...] | None:
    if not shutil.which("gitleaks"):
        return None
    out = subprocess.run(["gitleaks", "version"], capture_output=True, text=True).stdout
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", out)
    return tuple(int(x) for x in m.groups()) if m else None


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Scan for secrets, allowing only documented dev defaults.")
    ap.add_argument("--root", type=Path, default=HERE.parents[1])
    ap.add_argument("--parity-only", action="store_true", help="check the two lists agree; do not scan")
    ap.add_argument("--commits", metavar="REVS", help="scan these commits' changes, not the tree")
    args = ap.parse_args(argv)
    root = args.root.resolve()

    try:
        problems = parity(root)
    except (ValueError, KeyError, OSError, tomllib.TOMLDecodeError) as e:
        print(f"FAIL the allowlists cannot be read: {e}")
        return 1
    for p in problems:
        print(f"FAIL {p}")
    if args.parity_only:
        return 1 if problems else 0

    version = gitleaks_version()
    if version is None or version < MIN_VERSION:
        have = "not installed" if version is None else "version " + ".".join(map(str, version))
        print(f"FAIL gitleaks 8.19 or later is needed ({have}); install or upgrade it: "
              "https://github.com/gitleaks/gitleaks#installing (Homebrew: brew install gitleaks)")
        return 2
    common = ["--config", str(root / ".gitleaks.toml"), "--gitleaks-ignore-path", str(root / ".gitleaksignore"),
              "--redact", "--exit-code", "1", "--no-banner", "--log-level", "warn", "--verbose"]
    if args.commits:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=root, env=env,
                             capture_output=True, text=True, check=True).stdout.strip()
        rel = os.path.relpath(root, top)
        scan = subprocess.run(["gitleaks", "git", top, "--log-opts", f"{args.commits} -- {rel}", *common],
                              cwd=root, env=env, capture_output=True, text=True)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            tree = committed_tree(root, Path(tmp)) or root
            scan = subprocess.run(["gitleaks", "dir", ".", *common], cwd=tree, capture_output=True, text=True)
    if scan.returncode != 0:
        print(scan.stdout[-6000:] + scan.stderr[-2000:])
        print("FAIL gitleaks found secrets (above, redacted). Remove them; a documented dev default goes in "
              "scripts/release/dev-default-secrets.toml and .gitleaks.toml together, with its reason.")
        problems.append("gitleaks")
    if not problems:
        what = f"in the changes of {args.commits}" if args.commits else "in the tree"
        print(f"check_secrets: ok, no secrets {what} beyond the documented dev defaults")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
