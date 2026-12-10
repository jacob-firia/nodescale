#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Build the application API reference from the stubs.

    python3 firmware/python/tools/build_api_docs.py           # writes docs/html/api/
    python3 firmware/python/tools/build_api_docs.py --check   # exits 1 if it is stale

Sphinx with sphinx-autoapi reads the .pyi stubs in firmware/python/stubs/ and
docs/api/features/ (statically: nothing is imported) and the project in
firmware/python/docs/api/ (conf.py, index.rst), and writes firmware/python/docs/html/api/: index.html, and
a page per module at autoapi/<dotted path as directories>/index.html (for
example autoapi/nodescale/dm/index.html). Warnings are errors.

The tools come from docs/api/requirements.txt, every version pinned, through
`uv run --with-requirements` (uv must be on PATH). The output is deterministic
(SOURCE_DATE_EPOCH, no dates, the build's bookkeeping removed), so it is
committed and --check rebuilds it into a temporary directory and compares.
After changing a stub, conf.py, index.rst or a pinned version, run this and
commit docs/html/api/ with the change.
"""

import argparse
import filecmp
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PYDIR = os.path.dirname(HERE)
SRC = os.path.join(PYDIR, "docs", "api")
OUT = os.path.join(PYDIR, "docs", "html", "api")
REQUIREMENTS = os.path.join(SRC, "requirements.txt")
PYTHON = "3.12"

# What Sphinx writes for its own incremental builds, not for a reader. Sphinx 9
# also makes _sources/ with html_copy_source off, empty; git cannot hold an
# empty folder, so left in place it makes every --check report the HTML stale.
BOOKKEEPING = [".buildinfo", ".buildinfo.bak", ".doctrees", "objects.inv", "_sources"]


def build(out):
    """Build into @p out (replaced). Returns sphinx-build's exit status."""
    if os.path.exists(out):
        shutil.rmtree(out)
    env = dict(os.environ)
    env["SOURCE_DATE_EPOCH"] = "0"
    env["PYTHONHASHSEED"] = "0"
    env["LC_ALL"] = "C.UTF-8"
    env["TZ"] = "UTC"
    with tempfile.TemporaryDirectory(prefix="api-doctrees-") as doctrees:
        cmd = [
            "uv", "run", "--quiet", "--no-project", "--python", PYTHON,
            "--with-requirements", REQUIREMENTS,
            "sphinx-build", "-b", "html", "-W", "--keep-going", "-q",
            "-E", "-d", doctrees, SRC, out,
        ]
        rc = subprocess.call(cmd, env=env)
    for name in BOOKKEEPING:
        path = os.path.join(out, name)
        if os.path.isdir(path):
            shutil.rmtree(path)
        elif os.path.exists(path):
            os.remove(path)
    # The theme's source maps serve only a browser's developer tools.
    for root, _dirs, files in os.walk(out):
        for f in files:
            if f.endswith(".map"):
                os.remove(os.path.join(root, f))
    return rc


def differences(a, b):
    """Paths, relative to the trees, that differ between @p a and @p b."""
    out = []
    cmp = filecmp.dircmp(a, b)

    def walk(c, rel):
        for name in c.left_only:
            out.append(os.path.join(rel, name) + " (only in the committed tree)")
        for name in c.right_only:
            out.append(os.path.join(rel, name) + " (only in the rebuild)")
        _, mismatch, errors = filecmp.cmpfiles(c.left, c.right, c.common_files, shallow=False)
        out.extend(os.path.join(rel, name) for name in mismatch + errors)
        for name, sub in sorted(c.subdirs.items()):
            walk(sub, os.path.join(rel, name))

    walk(cmp, "")
    return sorted(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if the committed HTML is stale")
    args = ap.parse_args(argv)
    if shutil.which("uv") is None:
        print("build_api_docs: uv is not on PATH (https://docs.astral.sh/uv/)", file=sys.stderr)
        return 2
    if not args.check:
        rc = build(OUT)
        if rc == 0:
            print("wrote %s" % os.path.relpath(OUT))
        return rc
    with tempfile.TemporaryDirectory(prefix="api-html-") as tmp:
        fresh = os.path.join(tmp, "api")
        rc = build(fresh)
        if rc != 0:
            print("build_api_docs: the build failed (warnings are errors)", file=sys.stderr)
            return rc
        if not os.path.isdir(OUT):
            print("build_api_docs: %s is missing; run %s" % (os.path.relpath(OUT), os.path.relpath(__file__)),
                  file=sys.stderr)
            return 1
        stale = differences(OUT, fresh)
    if stale:
        print("build_api_docs: %s is stale; run python3 %s and commit it:" % (
            os.path.relpath(OUT), os.path.relpath(__file__)), file=sys.stderr)
        for path in stale:
            print("  " + path, file=sys.stderr)
        return 1
    print("%s is current" % os.path.relpath(OUT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
