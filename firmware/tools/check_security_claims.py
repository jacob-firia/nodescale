#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Hold docs/Security.md's claims to tests that exist.

    python3 tools/check_security_claims.py [--doc PATH]
    python3 tools/check_security_claims.py --self-test

The page names, on each protection's **Proof:** line, the tests that prove it:
`path::name` (the path from the repository root, the name a Python `def`, a C
function or a shell function in that file) or a path alone for a whole test
file. Board claims are `board:<name>`, defined once each in the page's last
section, "What only a board can prove".

Fails (exit 1), naming each problem, when:
  - a named file does not exist, or holds no definition of the named test;
  - a numbered protection (`## <n>. ...`) has no **Proof:** line, or one that
    names no test;
  - a board claim is used but not defined, defined twice, or defined but used
    by no protection and listed outside "Board claims that are not about
    security".

`--board-claims` prints the defined board claims, one per line, for a product
that keeps its own register of board tests to check itself against.
Exits 0 when every claim holds, 2 on a usage error.
"""

from __future__ import annotations

import argparse
import itertools
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FIRMWARE = os.path.normpath(os.path.join(HERE, ".."))
ROOT = os.path.normpath(os.path.join(FIRMWARE, ".."))
DOC = os.path.join(FIRMWARE, "docs", "Security.md")

BOARD_SECTION = "## What only a board can prove"
NOT_SECURITY = "Board claims that are not about security"
_TICK = re.compile(r"`([^`]+)`")
_BOARD = re.compile(r"`board:([a-z0-9-]+)`")
_PROTECTION = re.compile(r"^## (\d+)\. ", re.MULTILINE)


def _defines(path: str, name: str) -> bool:
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    n = re.escape(name)
    if path.endswith(".py"):
        return (
            re.search(rf"^\s*(async\s+)?def\s+{n}\s*\(", text, re.MULTILINE) is not None
        )
    if path.endswith((".c", ".h")):
        # A function definition: a return type and the name at a line's start, then '('.
        return (
            re.search(rf"^[A-Za-z_][\w \t\*]*\b{n}\s*\(", text, re.MULTILINE)
            is not None
        )
    if path.endswith(".sh"):
        return (
            re.search(rf"^\s*(function\s+)?{n}\s*\(\)", text, re.MULTILINE) is not None
        )
    return False


def _proof_refs(line: str) -> list[str]:
    return [t for t in _TICK.findall(line) if "/" in t]


def check(doc: str, root: str) -> list[str]:
    with open(doc, encoding="utf-8") as f:
        text = f.read()
    problems: list[str] = []
    if BOARD_SECTION not in text:
        return [f"no '{BOARD_SECTION}' section"]
    body, board = text.split(BOARD_SECTION, 1)

    defined: dict[str, int] = {}
    for line in board.splitlines():
        m = re.match(r"^- `board:([a-z0-9-]+)`:", line)
        if m:
            defined[m.group(1)] = defined.get(m.group(1), 0) + 1
    for name, count in defined.items():
        if count > 1:
            problems.append(f"board:{name} is defined {count} times")
    other = board.partition(NOT_SECURITY)[2]
    not_security = set(_BOARD.findall(other))

    used: set[str] = set()
    starts = [m.start() for m in _PROTECTION.finditer(body)] + [len(body)]
    for start, end in itertools.pairwise(starts):
        section = body[start:end]
        title = section.splitlines()[0][3:]
        proofs = [
            ln for ln in _joined_bullets(section) if ln.startswith("- **Proof:**")
        ]
        if not proofs:
            problems.append(f"'{title}' has no **Proof:** line")
        for proof in proofs:
            refs = _proof_refs(proof)
            if not refs:
                problems.append(f"'{title}': its **Proof:** line names no test")
            for ref in refs:
                path, _, name = ref.partition("::")
                full = os.path.join(root, path)
                if not os.path.isfile(full):
                    problems.append(f"'{title}': {path} does not exist")
                elif name and not _defines(full, name):
                    problems.append(f"'{title}': {path} defines no {name}")
        for name in _BOARD.findall(section):
            used.add(name)
            if name not in defined:
                problems.append(
                    f"'{title}': board:{name} is not defined in '{BOARD_SECTION[3:]}'"
                )
    for name in defined:
        if name not in used and name not in not_security:
            problems.append(f"board:{name} is defined but no protection names it")
    return problems


def _joined_bullets(section: str) -> list[str]:
    """The section's top-level bullets, each with its indented continuation lines joined on."""
    out: list[str] = []
    in_bullet = False
    for line in section.splitlines():
        if line.startswith("- "):
            out.append(line)
            in_bullet = True
        elif in_bullet and line.startswith("  ") and line.strip():
            out[-1] += " " + line.strip()
        else:
            in_bullet = False
    return out


def board_claims(doc: str) -> list[str]:
    with open(doc, encoding="utf-8") as f:
        board = f.read().split(BOARD_SECTION, 1)[-1]
    return re.findall(r"^- `board:([a-z0-9-]+)`:", board, re.MULTILINE)


def self_test() -> int:
    fails = 0

    def expect(name: str, problems: list[str], want: str | None) -> None:
        nonlocal fails
        ok = (not problems) if want is None else any(want in p for p in problems)
        print(f"  {'ok' if ok else 'FAIL'}: {name}" + ("" if ok else f" ({problems})"))
        fails += not ok

    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "t"))
        with open(os.path.join(tmp, "t", "test_a.py"), "w") as f:
            f.write("def test_one():\n    pass\n")
        with open(os.path.join(tmp, "t", "test_b.c"), "w") as f:
            f.write("static void test_two(void)\n{\n}\n")
        good = (
            "# Page\n\n## 1. A\n\n- **Covers:** x\n- **Proof:** `t/test_a.py::test_one`,\n"
            "  `t/test_b.c::test_two`\n- **Board:** `board:b1`\n\n"
            f"{BOARD_SECTION}\n\n- `board:b1`: a claim.\n\n{NOT_SECURITY}:\n\n- `board:b2`: another.\n"
        )
        doc = os.path.join(tmp, "doc.md")

        def run(text: str) -> list[str]:
            with open(doc, "w") as f:
                f.write(text)
            return check(doc, tmp)

        expect("a page whose tests exist passes", run(good), None)
        expect(
            "a renamed Python test fails",
            run(good.replace("test_one`", "test_uno`")),
            "defines no test_uno",
        )
        expect(
            "a renamed C test fails",
            run(good.replace("test_two`", "test_dos`")),
            "defines no test_dos",
        )
        expect(
            "a moved file fails",
            run(good.replace("t/test_a.py", "t/test_z.py")),
            "does not exist",
        )
        expect(
            "a protection with no proof fails",
            run(good.replace("- **Proof:**", "- **Seen:**")),
            "no **Proof:**",
        )
        expect("an undefined board claim fails", run(good.replace("**Board:** `board:b1`", "**Board:** `board:b9`")),
               "board:b9 is not defined")  # fmt: skip
        expect("an unused security board claim fails", run(good.replace("- **Board:** `board:b1`\n", "")),
               "board:b1 is defined but")  # fmt: skip

        # The real page, with its first named test renamed, must fail.
        real = os.path.join(tmp, "real.md")
        shutil.copy(DOC, real)
        with open(real, encoding="utf-8") as f:
            text = f.read()
        first = next(
            r
            for line in text.splitlines()
            if "**Proof:**" in line
            for r in _proof_refs(line)
            if "::" in r
        )
        with open(real, "w", encoding="utf-8") as f:
            f.write(text.replace(first, first + "_renamed", 1))
        expect(
            f"the real page with {first.split('::')[1]} renamed fails",
            check(real, ROOT),
            "_renamed",
        )
    print(
        f"check_security_claims --self-test: {'ok' if not fails else f'{fails} failed'}"
    )
    return 1 if fails else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    ap.add_argument("--doc", default=DOC)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--board-claims", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.board_claims:
        print("\n".join(board_claims(args.doc)))
        return 0
    problems = check(args.doc, ROOT)
    for p in problems:
        print(f"check_security_claims: {p}", file=sys.stderr)
    if problems:
        return 1
    with open(args.doc, encoding="utf-8") as f:
        text = f.read()
    tests = sum(
        len(_proof_refs(ln))
        for ln in _joined_bullets(text)
        if ln.startswith("- **Proof:**")
    )
    print(
        f"check_security_claims: ok ({tests} tests named, {len(board_claims(args.doc))} board claims)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
