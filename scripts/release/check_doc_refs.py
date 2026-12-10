# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Check that every file a doc or a comment names is in this repository.

    python3 -I scripts/release/check_doc_refs.py [--root DIR] [--update]

A reader has only this repository, so a path the docs or the comments send them to has to be
in it. The check reads every tracked Markdown and reStructuredText file (outside fenced code
blocks) and the comments and docstrings of the source files, and fails on:

- a Markdown link `[text](target)` whose target, taken relative to the file, is not a tracked
  file or folder;
- a path written in prose or a comment (`some/dir/file.ext`, a folder `ports/wp2/`, or a bare
  `<name>.md`) that names no tracked file. A path may be written relative to the file, to any
  folder above it, or to the repository root, or as the tail of a longer path
  (`mp/vm.c` for `firmware/node/mp/vm.c`). A path that starts with `./` or `../` is
  taken relative to the file only, and may not climb above the repository.

Not checked: URLs, absolute paths (`/etc/...`, the files of a running host), anything holding a
placeholder (`<board>`, `*`, `{x}`, `$VAR`, `...`), build output (a path through `dist/`,
`build/`, `generated/`, `autogen/`, `node_modules/`, `.venv/`), a `config/` header the vendor
toolchain writes, a commented-out `#include`, and fenced code blocks, whose commands run in a folder the
block sets and may name files they create. A path in another project's tree passes when the
comment names that project (the SDK, OpenThread, wsbrd, MicroPython, upstream) on the path's
line or the six before it, unless it is a doc or starts with one of this repository's own
top-level folders. A trailing `:line` or `:first-last` is dropped before the path is looked
up. Also not read: the vendored MicroPython tree, the generated HTML docs, the licence texts,
and the changelog, which records files as they were when each release shipped.

Fix a failure by pointing at the file that is here, or by rewriting the sentence so it stands
without the reference. `scripts/release/doc-refs-baseline.txt` lists known failures as
`path<TAB>reference`; a listed pair does not fail, and `--update` rewrites the list to the
failures found now. The list may only shrink. Exit 0 when clean, 1 with one line per failure.
Standard library only.
"""

from __future__ import annotations

import argparse
import io
import os
import posixpath
import re
import subprocess
import sys
import tokenize
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASELINE = "scripts/release/doc-refs-baseline.txt"

SKIP_PREFIXES = ("firmware/micropython/", "firmware/python/docs/html/", "LICENSES/", "changelog.d/")
SKIP_FILES = {"CHANGELOG.md", BASELINE}
DOCS = (".md", ".rst")
C_LIKE = (".c", ".h", ".cc", ".cpp", ".ts", ".tsx", ".js", ".mjs", ".cjs", ".css")
HASH = (".sh", ".bash", ".yml", ".yaml", ".toml", ".mk", ".cmake", ".cfg", ".ini", ".conf")
HASH_NAMES = ("Makefile", "CMakeLists.txt", "Dockerfile", "Caddyfile")
PY = (".py", ".pyi")

EXTS = {"md", "rst", "txt", "py", "pyi", "c", "h", "cc", "cpp", "ts", "tsx", "js", "mjs", "cjs",
        "json", "yaml", "yml", "toml", "sh", "mk", "cmake", "ini", "cfg", "conf", "lua", "html",
        "css", "slcp"}
BUILD_OUTPUT = {"dist", "build", "generated", "node_modules", ".venv", "__pycache__", "web-build",
                "autogen"}
# A third-party tree a comment may cite a file of, by its name on the same line or the six before.
UPSTREAM = re.compile(r"\b(SDK|SISDK\w*|slc|Simplicity|OpenThread|ot-br-posix|wsbrd|wisun-br-linux|"
                      r"ot-daemon|MicroPython|upstream|Sphinx)\b")

# A token is a run between spaces, backticks, quotes, brackets and list punctuation.
TOKEN = re.compile(r"[^\s`'\"()\[\],;|]+")
PATHLIKE = re.compile(r"(?:\.\.?/)*[\w@+.-]+(?:/[\w@+.-]+)*/?")
PLACEHOLDER = re.compile(r"[<>*{}$%=~^\\…]|://|\.\.\.")
MD_LINK = re.compile(r"\]\(\s*<?([^)\s>]+)")
FENCE = re.compile(r"^\s*(```|~~~)")


def tracked(root: Path) -> list[str]:
    # A hook runs with GIT_DIR set; drop git's variables so ls-files lists `root` itself.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    out = subprocess.run(["git", "ls-files", "-z"], cwd=root, env=env, capture_output=True,
                         check=True).stdout
    return [p for p in out.decode().split("\0") if p]


class Tree:
    """The tracked files and folders, and every tail of their paths."""

    def __init__(self, files: list[str]) -> None:
        self.paths: set[str] = set(files)
        self.names: set[str] = set()
        self.tails: set[str] = set()
        for f in files:
            parts = f.split("/")
            self.names.add(parts[-1])
            for i in range(len(parts) - 1):
                self.paths.add("/".join(parts[: i + 1]))
            for i in range(len(parts)):
                for j in range(i + 1, len(parts) + 1):
                    self.tails.add("/".join(parts[i:j]))
        self.top = {f.split("/")[0] for f in files}

    def has(self, rel: str) -> bool:
        return rel in self.paths


def segments(rel: str, text: str) -> list[tuple[int, str]]:
    """The (line, text) pieces of a file that are prose: doc text or comments."""
    if rel.endswith(DOCS):
        out, fenced = [], False
        for n, line in enumerate(text.splitlines(), 1):
            if FENCE.match(line):
                fenced = not fenced
                continue
            if not fenced:
                out.append((n, line))
        return out
    if rel.endswith(PY):
        return python_comments(text)
    if rel.endswith(C_LIKE):
        return c_comments(text)
    if rel.endswith(HASH) or posixpath.basename(rel) in HASH_NAMES:
        out = []
        for n, line in enumerate(text.splitlines(), 1):
            m = re.search(r"(?:^|\s)#(\s.*|!.*)?$", line)
            if m:
                out.append((n, m.group(1) or ""))
        return out
    return []


def python_comments(text: str) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError, IndentationError):
        return out
    prev = tokenize.NEWLINE
    for t in toks:
        if t.type == tokenize.COMMENT:
            out.append((t.start[0], t.string))
        elif t.type == tokenize.STRING and prev in (tokenize.NEWLINE, tokenize.INDENT,
                                                     tokenize.DEDENT, tokenize.ENCODING):
            for i, line in enumerate(t.string.splitlines()):
                out.append((t.start[0] + i, line))
        if t.type not in (tokenize.COMMENT, tokenize.NL):
            prev = t.type
    return out


def c_comments(text: str) -> list[tuple[int, str]]:
    """Comments of C, CSS and JavaScript-like text, skipping string literals."""
    out: list[tuple[int, str]] = []
    i, n, line = 0, len(text), 1
    while i < n:
        c = text[i]
        if c == "\n":
            line += 1
            i += 1
        elif c in "'\"`":
            j = i + 1
            while j < n and text[j] != c:
                if text[j] == "\\":
                    j += 1
                elif text[j] == "\n" and c != "`":
                    break
                j += 1
            line += text.count("\n", i, j)
            i = j + 1
        elif text.startswith("//", i) and (i == 0 or text[i - 1] != "\\"):
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append((line, text[i + 2: j]))
            i = j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j
            for k, piece in enumerate(text[i + 2: j].split("\n")):
                out.append((line + k, piece))
            line += text.count("\n", i, j)
            i = j + 2
        else:
            i += 1
    return out


def candidates(line: str, doc: bool, top: set[str]) -> list[tuple[str, bool]]:
    """(reference, is_link) for each path the line names; `top` is the root's own entries."""
    refs: list[tuple[str, bool]] = []
    if doc:
        for m in MD_LINK.finditer(line):
            target = m.group(1)
            if re.match(r"^[a-zA-Z][\w+.-]*:", target) or target.startswith(("#", "/")):
                continue
            refs.append((target.split("#")[0].split("?")[0], True))
        line = MD_LINK.sub("](", line)
    for m in TOKEN.finditer(line):
        tok = m.group(0)
        if PLACEHOLDER.search(tok) or tok.startswith("@"):
            continue
        tok = re.sub(r":\d+(?:-\d+)?$", "", tok.rstrip(".:!?"))  # a path:line reference
        if not PATHLIKE.fullmatch(tok) or re.search(r"/\.\w+$", tok):
            continue
        parts = [p for p in tok.split("/") if p not in ("", ".", "..")]
        if not parts or any(p in BUILD_OUTPUT for p in parts):
            continue
        last = parts[-1]
        ext = last.rsplit(".", 1)[1] if "." in last.strip(".") else ""
        relative = tok.startswith(("./", "../"))
        if last.endswith(".h") and "config" in parts[:-1] and parts[0] not in top:
            continue  # the vendor toolchain writes a project's config headers
        if "/" in tok.rstrip("/"):
            if tok.endswith("/"):
                if not relative and parts[0] not in top:
                    continue
            elif ext not in EXTS:
                continue
        elif ext not in ("md", "rst"):
            continue
        refs.append((tok, False))
    return refs


def resolves(ref: str, rel: str, tree: Tree, link: bool) -> str | None:
    """None when `ref`, written in `rel`, names a tracked path; otherwise why not."""
    ref = ref.rstrip("/")
    if not ref:
        return None
    here = posixpath.dirname(rel)
    if link or ref.startswith("../"):
        target = posixpath.normpath(posixpath.join(here, ref))
        if target == ".." or target.startswith("../"):
            return "climbs above the repository"
        return None if target == "." or tree.has(target) else "is not in the repository"
    d = here
    while True:
        if tree.has(posixpath.normpath(posixpath.join(d, ref)) if d else posixpath.normpath(ref)):
            return None
        if not d:
            break
        d = posixpath.dirname(d)
    if "/" not in ref:
        return None if ref in tree.names else "is not in the repository"
    return None if posixpath.normpath(ref) in tree.tails else "is not in the repository"


def third_party(ref: str, top: set[str]) -> bool:
    """Whether `ref` can be a path in another project's tree: not a doc, not one of ours."""
    first = ref.lstrip("./").split("/")[0]
    return not ref.startswith("../") and not ref.endswith(DOCS) and first not in top


def check(root: Path) -> list[tuple[str, int, str, str]]:
    """Every (file, line, reference, why) under `root` that names no tracked path."""
    files = tracked(root)
    tree = Tree(files)
    bad = []
    for rel in files:
        if rel in SKIP_FILES or rel.startswith(SKIP_PREFIXES):
            continue
        p = root / rel
        if p.is_symlink() or not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        doc = rel.endswith(".md")
        seen = set()
        pieces = segments(rel, text)
        by_line: dict[int, str] = {}
        for n, piece in pieces:
            by_line[n] = by_line.get(n, "") + " " + piece
        for n, piece in pieces:
            if re.match(r"\s*#\s*include\b", piece):
                continue  # code commented out, not prose
            for ref, link in candidates(piece, doc, tree.top):
                why = resolves(ref, rel, tree, link)
                if why and third_party(ref, tree.top) and any(UPSTREAM.search(by_line.get(k, ""))
                                                    for k in range(n - 6, n + 1)):
                    continue
                if why and (n, ref) not in seen:
                    seen.add((n, ref))
                    bad.append((rel, n, ref, why))
    return bad


def read_baseline(root: Path) -> set[tuple[str, str]]:
    p = root / BASELINE
    if not p.is_file():
        return set()
    pairs = set()
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#") and "\t" in line:
            path, ref = line.split("\t", 1)
            pairs.add((path, ref))
    return pairs


def write_baseline(root: Path, pairs: set[tuple[str, str]]) -> None:
    p = root / BASELINE
    head = []
    if p.is_file():
        head = [ln for ln in p.read_text(encoding="utf-8").splitlines() if ln.startswith("#")]
    body = [f"{a}\t{b}" for a, b in sorted(pairs)]
    p.write_text("\n".join(head + body) + "\n", encoding="utf-8")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Check that the paths docs and comments name exist.")
    ap.add_argument("--root", type=Path, default=HERE.parents[1])
    ap.add_argument("--update", action="store_true",
                    help="rewrite the baseline to today's failures")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    bad = check(root)
    if args.update:
        write_baseline(root, {(f, r) for f, _, r, _ in bad})
        print(f"check_doc_refs: baseline holds {len({(f, r) for f, _, r, _ in bad})} reference(s)")
        return 0
    known = read_baseline(root)
    new = [b for b in bad if (b[0], b[2]) not in known]
    for rel, n, ref, why in new:
        print(f"FAIL {rel}:{n}: `{ref}` {why}")
    gone = known - {(f, r) for f, _, r, _ in bad}
    if gone:
        print(f"check_doc_refs: {len(gone)} baseline reference(s) now resolve; run --update")
    if not new:
        listed = len({(f, r) for f, _, r, _ in bad})
        print(f"check_doc_refs: ok, every path the docs and comments name is here,"
              f" but the baseline's {listed}")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
