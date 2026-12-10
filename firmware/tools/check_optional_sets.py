#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fail on firmware C that uses an optional core set without its guard.

An image may leave out any core set shared/features_core.py lists in
OPTIONAL_SETS (firmware/cmake/optional_sets.cmake): its features.h then has
none of that set's names. So the core's C sources, and the boards' and meshes' beside it in
ports/, may name a set's generated identifiers (features_get_<set>(), its
struct, its constants and enums, FEATURE_KEY_<SET>) only inside
`#if defined(FEATURE_<SET>_ENABLED)` (or `#ifdef`), or in the `#else` of
`#if !defined(FEATURE_<SET>_ENABLED)`. An unguarded use compiles on every
image that carries the set and breaks the first one that does not.

    check_optional_sets.py [--firmware-dir DIR]   check the tree
    check_optional_sets.py --self-test            prove it fails on an unguarded use
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

FIRMWARE = Path(__file__).resolve().parent.parent
SHARED = FIRMWARE.parent / "shared"
SKIP = {"simplicity_sdk_2026.6.1", "micropython", "build", "tests", "autogen", "gen"}
COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
STRING = re.compile(r'"(?:\\.|[^"\\\n])*"')
DIRECTIVE = re.compile(r"^\s*#\s*(if|ifdef|ifndef|elif|else|endif)\b(.*)$")


def optional_sets() -> dict[str, set[str]]:
    """Each opt_in core set's name, mapped to the C identifiers generated for it."""
    sys.path.insert(0, str(SHARED))
    import features_core  # noqa: PLC0415 (the shared folder is not a package)

    out: dict[str, set[str]] = {}
    for fs in features_core.CORE_FRAGMENT.feature_sets:
        if fs.name not in features_core.OPTIONAL_SETS:
            continue
        names = {f"features_get_{fs.name}", fs.c_struct_name or f"{fs.name}_properties_t",
                 f"FEATURE_KEY_{fs.name.upper()}"}
        names |= {c.name for c in fs.constants}
        for enum in fs.enums:
            names.add(enum.name)
            names |= {v.name for v in enum.values}
        out[fs.name] = names
    return out


def sources(firmware: Path) -> list[Path]:
    found = []
    for root in (firmware, firmware.parent / "ports"):
        for path in sorted([*root.rglob("*.c"), *root.rglob("*.h")]):
            if not SKIP & set(path.relative_to(root).parts):
                found.append(path)
    return found


def _guards(frame: tuple[str, bool], macro: str) -> bool:
    cond, in_else = frame
    named = re.search(rf"\b{macro}\b", cond) is not None
    negated = re.search(rf"!\s*defined\s*\(?\s*{macro}\b", cond) is not None or cond.startswith("!")
    return named and (negated == in_else)


def unguarded(path: Path, sets: dict[str, set[str]]) -> list[str]:
    text = STRING.sub('""', COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), path.read_text(errors="replace")))
    problems = []
    stack: list[tuple[str, bool]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        m = DIRECTIVE.match(line)
        if m:
            kind, rest = m.group(1), m.group(2).strip()
            if kind == "ifdef":
                stack.append((f"defined({rest})", False))
            elif kind == "ifndef":
                stack.append((f"!defined({rest})", False))
            elif kind == "if":
                stack.append((rest, False))
            elif kind == "elif" and stack:
                stack[-1] = (rest, False)
            elif kind == "else" and stack:
                stack[-1] = (stack[-1][0], True)
            elif kind == "endif" and stack:
                stack.pop()
            continue
        for name, idents in sets.items():
            macro = f"FEATURE_{name.upper()}_ENABLED"
            for ident in idents:
                if re.search(rf"\b{re.escape(ident)}\b", line) and not any(_guards(f, macro) for f in stack):
                    problems.append(f"{path}:{lineno}: {ident} (set {name}) outside #if defined({macro})")
    return problems


def check(firmware: Path) -> list[str]:
    sets = optional_sets()
    return [p for path in sources(firmware) for p in unguarded(path, sets)]


def self_test() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "firmware"
        (root / "node").mkdir(parents=True)
        (root.parent / "ports").mkdir()
        good = root / "node" / "good.c"
        good.write_text(
            "#if defined(FEATURE_THRDNET_ENABLED)\nvoid a(void) { features_get_thrdnet(); }\n#endif\n"
            "#if !defined(FEATURE_THRDNET_ENABLED)\nvoid b(void) {}\n#else\n"
            "void c(void) { (void)THRDNET_RSSI_NONE; }\n#endif\n"
            "// features_get_thrdnet() in a comment\n"
        )
        if check(root):
            print("check_optional_sets self-test: FAILED, a guarded use was refused", file=sys.stderr)
            return 1
        shutil.copy(good, root / "node" / "bad.c")
        (root / "node" / "bad.c").write_text(good.read_text() + "void d(void) { features_get_tagctl(); }\n")
        if not check(root):
            print("check_optional_sets self-test: FAILED, an unguarded use passed", file=sys.stderr)
            return 1
    print("check_optional_sets self-test: ok")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--firmware-dir", type=Path, default=FIRMWARE)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    problems = check(args.firmware_dir)
    for p in problems:
        print(p, file=sys.stderr)
    if problems:
        return 1
    print(f"check_optional_sets: ok ({', '.join(sorted(optional_sets()))})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
