# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A bundle's limits live in one file, shared/spec/bundle_limits.py, and the node agrees with it.

    uv run --no-project --with pytest==8.4.2 python -m pytest -q firmware/python/tests/test_bundle_limits.py

The node's parser (firmware/core/ota/bundle.h and bundle.c) is C, so it keeps its own numbers.
Every Python program that checks a bundle reads them from bundle_limits: the bundle tool, the
gateway's upload check, `nodescale app check` and the SDK's in-memory node (`nodescale app
test`). This test fails when the C numbers and bundle_limits disagree, and when one of those
programs sets a limit of its own. It also fails when the AppGuide quotes a number that
bundle_limits does not hold.
"""

import ast
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PYDIR = os.path.dirname(HERE)
FRAMEWORK_DIR = os.path.normpath(os.path.join(PYDIR, "..", ".."))
sys.path.insert(0, os.path.join(PYDIR, "tools"))

import bundle_limits as limits  # noqa: E402

BUNDLE_H = os.path.join(FRAMEWORK_DIR, "firmware", "core", "ota", "bundle.h")
BUNDLE_C = os.path.join(FRAMEWORK_DIR, "firmware", "core", "ota", "bundle.c")
GATEWAY = os.path.join(FRAMEWORK_DIR, "gateway", "gateway-server", "src")

#: The Python programs that check a bundle. Each must take its limits from bundle_limits.
READERS = [
    os.path.join(PYDIR, "tools", "bundle.py"),
    os.path.join(PYDIR, "sdk", "src", "nodescale_sdk", "check.py"),
    os.path.join(PYDIR, "sdk", "src", "nodescale_sdk", "testing", "datamodel.py"),
    os.path.join(GATEWAY, "core", "firmware", "constants", "firmware_constants.py"),
    os.path.join(GATEWAY, "core", "firmware", "rules", "bundle_rules.py"),
    os.path.join(GATEWAY, "core", "firmware", "rules", "bundle_schemas.py"),
]

#: A name that holds one of the limits, in any of the programs above.
LIMIT_NAME = re.compile(
    r"^(BUNDLE_)?(MAGIC|PREFIX_LEN|HASH_LEN|SIG_P256|SIG_LEN|HEADER_MAX|MAX_FILES|PATH_MAX|SEGMENT|APP_NAME|APP_PATTERN|"
    r"VERSION|VERSION_PATTERN|PACK|PACK_PATTERN|CORE_MAX|SET_NAME|TRIAL_(MIN|MAX|DEFAULT)(_S)?|"
    r"SLOT_PAGES?|FS_BYTES|MAX_BUNDLE_BYTES|BIN_MAX|MAX_(LEARNED|APP)_SETS|MAX_SCHEMA_BYTES)$"
)


def _defines():
    with open(BUNDLE_H) as f:
        return {m.group(1): m.group(2) for m in re.finditer(r"^#define\s+(BUNDLE_\w+)\s+(\S+)", f.read(), re.M)}


def test_the_c_header_holds_the_same_limits():
    d = _defines()
    assert d["BUNDLE_MAGIC"] == '"%s"' % limits.MAGIC.decode()
    assert int(d["BUNDLE_PREFIX_LEN"]) == limits.PREFIX_LEN
    assert int(d["BUNDLE_HASH_LEN"]) == limits.HASH_LEN
    assert int(d["BUNDLE_SIG_P256"]) == limits.SIG_P256
    assert int(d["BUNDLE_SIG_LEN"]) == limits.SIG_LEN
    assert int(d["BUNDLE_HEADER_MAX"]) == limits.HEADER_MAX
    assert int(d["BUNDLE_MAX_FILES"]) == limits.MAX_FILES
    assert int(d["BUNDLE_CORE_MAX"]) == limits.CORE_MAX
    assert int(d["BUNDLE_TRIAL_DEFAULT_S"]) == limits.TRIAL_DEFAULT_S
    # The C buffers hold the NUL as well.
    assert int(d["BUNDLE_PATH_MAX"]) == limits.PATH_MAX + 1
    assert int(d["BUNDLE_APP_MAX"]) == limits.APP_NAME_MAX + 1
    assert int(d["BUNDLE_VERSION_MAX"]) == limits.VERSION_MAX + 1
    assert int(d["BUNDLE_PACK_MAX"]) == limits.PACK_MAX + 1
    assert int(d["BUNDLE_SET_NAME_MAX"]) == limits.SET_NAME_MAX + 1


def test_the_patterns_hold_the_lengths_they_name():
    for pattern, most in (
        (limits.APP_NAME, limits.APP_NAME_MAX),
        (limits.VERSION, limits.VERSION_MAX),
        (limits.PACK, limits.PACK_MAX),
        (limits.SET_NAME, limits.SET_NAME_MAX),
    ):
        assert pattern.pattern.endswith("{1,%d}$" % most), pattern.pattern


def test_the_c_parser_takes_the_same_trial_range_and_reserved_file():
    with open(BUNDLE_C) as f:
        src = f.read()
    assert "v >= %d && v <= %d" % (limits.TRIAL_MIN_S, limits.TRIAL_MAX_S) in src
    for name in limits.RESERVED_FILES:
        assert '"%s"' % name in src


def test_the_paths_the_node_takes():
    ok = ["main.py", "lib/nodescale_features/envsns.py", "a" * limits.PATH_MAX]
    bad = ["", "/main.py", "lib/", "lib//x.py", "./x.py", "../x.py", "lib/../x", "a b.py", "a" * (limits.PATH_MAX + 1)]
    assert [p for p in ok if not limits.path_ok(p)] == []
    assert [p for p in bad if limits.path_ok(p)] == []


def _literal(node):
    """A value written out in place: a number, bytes, a string, or re.compile of a string."""
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.BinOp):
        return _literal(node.left) and _literal(node.right)
    if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "compile":
        return bool(node.args) and isinstance(node.args[0], ast.Constant)
    return False


def test_no_program_that_checks_a_bundle_sets_a_limit_of_its_own():
    own = []
    for path in READERS:
        with open(path) as f:
            tree = ast.parse(f.read(), path)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Assign, ast.AnnAssign)) or node.value is None:
                continue
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and LIMIT_NAME.search(target.id) and _literal(node.value):
                    own.append("%s:%d %s" % (os.path.relpath(path, FRAMEWORK_DIR), node.lineno, target.id))
    assert own == [], "set these from bundle_limits instead: %s" % own


def test_the_app_guide_quotes_the_limits():
    with open(os.path.join(PYDIR, "docs", "AppGuide.md")) as f:
        guide = f.read()
    start = guide.index("- **Limits:**")
    text = " ".join(guide[start : guide.index("\n- **", start + 1)].split())
    assert "%d files" % limits.MAX_FILES in text
    assert "up to %d characters" % limits.PATH_MAX in text
    assert "a %d KB header" % (limits.HEADER_MAX // 1024) in text
    assert "`%s` required" % limits.REQUIRED_FILE in text
    for name in limits.RESERVED_FILES:
        assert "`%s` reserved" % name in text
    assert "image slot (%d KB, in %d KB pages," % (limits.MAX_BUNDLE_BYTES // 1024, limits.SLOT_PAGE // 1024) in text
    assert "`.bin` over %d KB" % (limits.BIN_MAX // 1024) in text
    assert "LittleFS (%d KB," % (limits.FS_BYTES // 1024) in text


def test_the_longest_set_module_path_fits():
    """A set's module, in the hold too, fits a bundle path: a set name at its limit, compiled."""
    path = "hold/nodescale_features/%s.mpy" % ("s" * limits.SET_NAME_MAX)
    assert len(path) <= limits.PATH_MAX, path
