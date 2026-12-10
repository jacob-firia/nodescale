#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The core's tokenized-log formats, and the dictionary the gateway carries for them.

    python3 firmware/tools/log_formats.py            print the formats the sources log
    python3 firmware/tools/log_formats.py --check    fail if the dictionary lacks one
    python3 firmware/tools/log_formats.py --update   add the missing ones to it

A record names its format by a hash of the format's text (shared/log_record.py),
so the gateway decodes a core's records with a set of strings. A core's image
carries no formats of its own; the gateway takes them from
shared/log_formats_core.json: every format the core has logged to its ring in
any build, appended to and never pruned, so it decodes a core built before the
file's latest change as well as the newest.

The formats are the literals of the node core's C sources, under the firmware
folder and ports/, that can become a record: every log_ring_put() call, and every
core_log() call but one whose level is INFO or DEBUG (core_log() puts a record
only at WARNING and above; a level that is not a literal is kept). A format must
be a string literal, or adjacent literals: a macro in it (PRIu32, a tag) is
refused, as this scan cannot expand it.
"""

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FIRMWARE = os.path.normpath(os.path.join(HERE, ".."))
# The boards' and meshes' node code beside the firmware folder (ports/<board>/, ports/<mesh>/node/).
PORTS = os.path.normpath(os.path.join(FIRMWARE, "..", "ports"))
DICTIONARY = os.path.normpath(os.path.join(FIRMWARE, "..", "shared", "log_formats_core.json"))

# The node core's sources: everything but the SDKs, MicroPython, tests and generated code.
SKIP_DIRS = {"micropython", "simplicity_sdk", "gecko_sdk", "sdk", "tests", "build", "autogen", ".git"}
# A project's SDK folder carries its version (simplicity_sdk_2026.6.1/), and is often a tree of
# links into the shared SDK, which a clone with no SDK installed does not have: skipped by name.
SKIP_PREFIXES = ("simplicity_sdk_", "gecko_sdk_")
# Calls whose format follows the given number of arguments.
CALLS = {"core_log": 1, "log_ring_put": 2}
CALL = re.compile(r"\b(%s)\s*\(" % "|".join(CALLS))
# A core_log() level below WARNING, which never becomes a record (core_port.h's CORE_LOG_*, and
# the SDK's APP_LOG_LEVEL_* of the same numbers).
UNRECORDED_LEVEL = re.compile(r"(?:CORE_LOG|APP_LOG_LEVEL)_(?:INFO|DEBUG)|[34]")
_ESC = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "\\": "\\", '"': '"', "'": "'", "a": "\a",
        "b": "\b", "f": "\f", "v": "\v", "?": "?", "e": "\x1b"}


def _strip_comments(text):
    """C comments to spaces, string and character literals kept."""
    return re.sub(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'',
                  lambda m: m.group(0) if m.group(0)[0] in "\"'" else " " * len(m.group(0)),
                  text, flags=re.S)


def _unescape(body):
    out, i = [], 0
    while i < len(body):
        c = body[i]
        if c != "\\":
            out.append(c)
            i += 1
            continue
        n = body[i + 1]
        if n in "01234567":
            m = re.match(r"[0-7]{1,3}", body[i + 1:])
            out.append(chr(int(m.group(0), 8)))
            i += 1 + len(m.group(0))
        elif n == "x":
            m = re.match(r"[0-9a-fA-F]+", body[i + 2:])
            out.append(chr(int(m.group(0), 16)))
            i += 2 + len(m.group(0))
        else:
            out.append(_ESC.get(n, n))
            i += 2
    return "".join(out)


def _arguments(text, at):
    """The call's arguments from @p at (just past its "("), split at depth-0 commas."""
    args, depth, start, i = [], 0, at, at
    while i < len(text):
        c = text[i]
        if c == '"' or c == "'":
            m = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'').match(text, i)
            i = m.end()
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                args.append(text[start:i])
                return args
            depth -= 1
        elif c == "," and depth == 0:
            args.append(text[start:i])
            start = i + 1
        i += 1
    return args


def formats_in(path):
    """[(line, format)] for each call in @p path; raises ValueError on a format that is not literal."""
    with open(path, encoding="utf-8", errors="replace") as f:
        text = _strip_comments(f.read())
    found = []
    for m in CALL.finditer(text):
        line_start = text.rfind("\n", 0, m.start()) + 1
        if text[line_start:m.start()].lstrip().startswith("#"):
            continue   # the macro's own definition
        args = _arguments(text, m.end())
        skip = CALLS[m.group(1)]
        if len(args) <= skip:
            continue
        if m.group(1) == "core_log" and UNRECORDED_LEVEL.fullmatch(args[0].strip()):
            continue   # printed, never recorded
        arg = args[skip].strip()
        if "char" in arg and "*" in arg:
            continue   # a declaration or the definition
        pieces = re.findall(r'"((?:\\.|[^"\\\n])*)"', arg)
        rest = re.sub(r'"(?:\\.|[^"\\\n])*"', "", arg).strip()
        line = text.count("\n", 0, m.start()) + 1
        if not pieces or rest:
            raise ValueError("%s:%d: %s's format is not a string literal: %s" % (path, line, m.group(1), arg))
        found.append((line, "".join(_unescape(p) for p in pieces)))
    return found


def scan(root=None):
    """{format: "file:line"} over the node core's sources: under root, or by default under the
    firmware folder and ports/, named from the folder that holds both."""
    roots, base = ([root], root) if root else ([FIRMWARE, PORTS], os.path.dirname(FIRMWARE))
    out = {}
    for top in roots:
        for dirpath, dirs, files in os.walk(top):
            dirs[:] = sorted(d for d in dirs
                             if d not in SKIP_DIRS and not d.startswith(".") and not d.startswith(SKIP_PREFIXES))
            for name in sorted(files):
                if not name.endswith((".c", ".h")):
                    continue
                path = os.path.join(dirpath, name)
                for line, fmt in formats_in(path):
                    out.setdefault(fmt, "%s:%d" % (os.path.relpath(path, base), line))
    return out


def load(path=DICTIONARY):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)["formats"]
    except FileNotFoundError:
        return []


def save(formats, path=DICTIONARY):
    doc = {
        "about": "The core's tokenized-log formats since 0.7.0: written by "
                 "firmware/tools/log_formats.py --update, appended to and never pruned.",
        "source": "core",
        "formats": sorted(set(formats)),
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
        f.write("\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="fail if the dictionary lacks a format")
    g.add_argument("--update", action="store_true", help="add the missing formats to the dictionary")
    a = ap.parse_args()
    try:
        found = scan()
    except ValueError as e:
        sys.exit(str(e))
    known = set(load())
    missing = sorted(set(found) - known)
    if a.check:
        for fmt in missing:
            print("missing from %s: %r (%s)" % (os.path.relpath(DICTIONARY), fmt, found[fmt]))
        if missing:
            sys.exit("run firmware/tools/log_formats.py --update")
        print("%d formats in the sources, all in the dictionary (%d)" % (len(found), len(known)))
    elif a.update:
        save(known | set(found))
        print("%d added; the dictionary holds %d" % (len(missing), len(known | set(found))))
    else:
        for fmt, where in sorted(found.items(), key=lambda kv: kv[1]):
            print("%-36s %r" % (where, fmt))


if __name__ == "__main__":
    main()
