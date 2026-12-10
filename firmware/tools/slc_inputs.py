#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0
"""Write a firmware project's configurator files from the SDK's and the project's changes.

    python3 -I tools/slc_inputs.py write <project dir> <sdk dir>
    python3 -I tools/slc_inputs.py --self-test

Some of what `slc generate` reads sits in the project's config/ folder: the Wi-SUN
configuration (.wisunconf) and the radio configuration (.radioconf), say. Each such file
starts as a copy of one the SDK ships, and the SDK's copy may not be published, so the
project keeps only what it changes, in <project dir>/slc_inputs.toml:

    [[file]]
    out = "config/wisun/wisun_settings.wisunconf"     # the file to write, in the project
    sdk = "wisun_config_generator/.../wisun_settings.wisunconf"   # the one it starts from
    set = { networkSize = "SL_WISUN_NETWORK_SIZE_MEDIUM" }  # JSON values to change
    [[file.insert]]                                   # text to add
    after = "</channel_config_entry>"                 # after the line holding this
    text = '''...'''

A bootloader lists its <project>.slpb the same way, with no changes: slc writes the
post-build steps from the profile the .slcp names, but only over a file already there, so
the build puts the SDK's profile in its place first.

Each `set` key must name exactly one "key": <JSON scalar> in the file, and each `after`
exactly one line, so an SDK whose file has moved on fails here instead of writing
something else. A file is written only when its text changes. A project with no
slc_inputs.toml has nothing to write; a config file it does not list is slc's to copy
from the SDK when it generates. tools/slc_generate.sh runs this before every
`slc generate`.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET

INPUTS = "slc_inputs.toml"
_SCALAR = r'"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?|true|false|null'


class InputError(Exception):
    pass


def _set(text: str, key: str, value: object, where: str) -> str:
    rx = re.compile(r'("' + re.escape(key) + r'"\s*:\s*)(' + _SCALAR + r")")
    hits = rx.findall(text)
    if len(hits) != 1:
        raise InputError(f'{where}: "{key}" is set {len(hits)} times in the SDK file, not once')
    return rx.sub(lambda m: m.group(1) + json.dumps(value), text)


def _insert(text: str, after: str, add: str, where: str) -> str:
    lines = text.splitlines(keepends=True)
    at = [i for i, line in enumerate(lines) if after in line]
    if len(at) != 1:
        raise InputError(f"{where}: {after!r} is on {len(at)} lines of the SDK file, not one")
    newline = "\r\n" if lines[at[0]].endswith("\r\n") else "\n"
    if not add.endswith("\n"):
        add += "\n"
    add = add.replace("\r\n", "\n").replace("\n", newline)
    return "".join(lines[: at[0] + 1]) + add + "".join(lines[at[0] + 1 :])


def render(entry: dict, sdk: str, where: str) -> str:
    """The text of one [[file]] entry: the SDK's file with the entry's changes."""
    src = os.path.join(sdk, entry["sdk"])
    try:
        with open(src, encoding="utf-8", newline="") as f:
            text = f.read()
    except OSError as e:
        raise InputError(f"{where}: cannot read the SDK's {entry['sdk']}: {e.strerror}") from e
    for key, value in entry.get("set", {}).items():
        text = _set(text, key, value, where)
    for ins in entry.get("insert", []):
        text = _insert(text, ins["after"], ins["text"], where)
    out = entry["out"]
    try:
        if out.endswith(".wisunconf"):
            json.loads(text)
        elif out.endswith((".radioconf", ".btconf", ".prioconf")):
            ET.fromstring(text.encode("utf-8"))
    except (ValueError, ET.ParseError) as e:
        raise InputError(f"{where}: the result does not parse: {e}") from e
    return text


def load(project: str) -> list[dict]:
    path = os.path.join(project, INPUTS)
    if not os.path.isfile(path):
        return []
    with open(path, "rb") as f:
        files = tomllib.load(f).get("file", [])
    slpb = os.path.basename(os.path.normpath(project)) + ".slpb"
    for i, entry in enumerate(files):
        out = entry.get("out", "")
        if not (out.startswith("config/") or out == slpb) or ".." in out.split("/") or "sdk" not in entry:
            raise InputError(f"{path}: file {i + 1} needs an `out` under config/ (or {slpb}) and an `sdk`")
    return files


def write(project: str, sdk: str) -> list[str]:
    """Write every file the project lists; the paths written, relative to the project."""
    written = []
    for entry in load(project):
        where = f"{os.path.join(project, INPUTS)} ({entry['out']})"
        text = render(entry, sdk, where)
        dest = os.path.join(project, entry["out"])
        try:
            with open(dest, encoding="utf-8", newline="") as f:
                if f.read() == text:
                    continue
        except OSError:
            pass
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        written.append(entry["out"])
    return written


def self_test() -> int:
    fails = 0

    def case(name: str, ok: bool) -> None:
        nonlocal fails
        print(f"  {'ok' if ok else 'FAIL'}: {name}")
        fails += not ok

    with tempfile.TemporaryDirectory() as tmp:
        sdk, proj = os.path.join(tmp, "sdk"), os.path.join(tmp, "app")
        os.makedirs(os.path.join(sdk, "w"))
        os.makedirs(proj)
        with open(os.path.join(sdk, "w", "a.wisunconf"), "w", newline="") as f:
            f.write('{\r\n  "size": "AUTO",\r\n  "phy": {\r\n    "mode": 2\r\n  }\r\n}')
        with open(os.path.join(sdk, "w", "a.radioconf"), "w") as f:
            f.write("<a>\n  <b>1</b>\n</a>\n")
        toml = os.path.join(proj, INPUTS)
        with open(toml, "w") as f:
            f.write('[[file]]\nout = "config/w/a.wisunconf"\nsdk = "w/a.wisunconf"\n'
                    'set = { size = "MEDIUM", mode = 3 }\n'
                    '[[file]]\nout = "config/r/a.radioconf"\nsdk = "w/a.radioconf"\n'
                    '[[file.insert]]\nafter = "<b>"\ntext = """  <c>2</c>"""\n')
        case("writes both files", write(proj, sdk) == ["config/w/a.wisunconf", "config/r/a.radioconf"])
        with open(os.path.join(proj, "config/w/a.wisunconf"), newline="") as f:
            got = f.read()
        case("sets the values and keeps the SDK file's line ends",
             got == '{\r\n  "size": "MEDIUM",\r\n  "phy": {\r\n    "mode": 3\r\n  }\r\n}')
        with open(os.path.join(proj, "config/r/a.radioconf")) as f:
            case("inserts after the line", f.read() == "<a>\n  <b>1</b>\n  <c>2</c>\n</a>\n")
        case("writes nothing when nothing changed", write(proj, sdk) == [])
        with open(toml, "a") as f:
            f.write('[[file]]\nout = "app.slpb"\nsdk = "w/a.radioconf"\n')
        case("writes the project's .slpb", write(proj, sdk) == ["app.slpb"])
        for name, body in (
            ("a key the SDK file lacks fails", 'set = { nothere = 1 }'),
            ("an anchor the SDK file lacks fails", '[[file.insert]]\nafter = "<z>"\ntext = "x"'),
            ("a result that does not parse fails", '[[file.insert]]\nafter = "<b>"\ntext = "<c>"'),
        ):
            with open(toml, "w") as f:
                f.write(f'[[file]]\nout = "config/r/a.radioconf"\nsdk = "w/a.radioconf"\n{body}\n')
            try:
                write(proj, sdk)
                case(name, False)
            except InputError:
                case(name, True)
        with open(toml, "w") as f:
            f.write('[[file]]\nout = "../a.radioconf"\nsdk = "w/a.radioconf"\n')
        try:
            write(proj, sdk)
            case("a file outside config/ fails", False)
        except InputError:
            case("a file outside config/ fails", True)
    print("slc_inputs self-test: " + ("ok" if not fails else f"{fails} failed"))
    return 1 if fails else 0


def main(argv: list[str]) -> int:
    if argv == ["--self-test"]:
        return self_test()
    if len(argv) != 3 or argv[0] != "write":
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    try:
        write(argv[1], argv[2])
    except InputError as e:
        print(f"slc_inputs: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
