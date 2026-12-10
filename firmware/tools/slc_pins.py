#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright Firia, Inc. and NodeScale contributors
"""Apply a project's pin settings to the config headers slc generates.

A firmware project keeps every setting it changes from the SDK's
defaults in its `.slcp`, as `configuration:` entries. `slc generate` writes
most of them into the generated config headers itself, but not the ones inside
a header's pin-tool section (`// <<< sl:start pin_tool >>>`): slc fills those
regions only from a board component or from Simplicity Studio's Pin Tool, and
these boards are custom, with no board component, and the build is headless.
Left alone, such a region is a commented-out example and a
`#warning "... not configured"`.

So after `slc generate`, this tool fills each region (`// $[TAG]` …
`// [TAG]$`) that holds a macro the `.slcp` names: every macro the `.slcp`
names gets its value, a macro slc already defined keeps its value, the rest
stay commented out, and the region's `#warning` goes. Regions the `.slcp` does
not touch are left as slc wrote them. Applying twice changes nothing.

    slc_pins.py apply <project dir>...   fill the regions in <dir>/config/*.h
    slc_pins.py check <project dir>...   fail if apply would change a header,
                                         or an entry names a macro no config
                                         header has
    slc_pins.py --self-test

A pin entry may not carry a `condition:`: a pin is the board's, not a
component's. Runs on the Python 3 standard library alone.
"""

import os
import re
import sys
import tempfile

REGION_START = re.compile(r"^\s*//\s*\$\[(?P<tag>[A-Za-z0-9_]+)\]\s*$")
DEFINE = re.compile(r"^\s*(?P<comment>//\s*)?#define\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s+(?P<value>.*?)\s*$")
GUARD = re.compile(r"^\s*#(ifndef|endif)\b")
WARNING = re.compile(r"^\s*(//\s*(TODO\s*)?)?#warning\b")

FLOW = re.compile(r"^-\s*\{(?P<body>.*)\}\s*$")
FIELD = re.compile(r"""\s*(?P<key>[a-z_]+)\s*:\s*(?P<val>'(?:[^']|'')*'|"[^"]*"|\[[^\]]*\]|[^,]*?)\s*(?:,|$)""")


class SlcpError(Exception):
    pass


def _scalar(text):
    text = text.strip()
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        if "\\" in text:
            raise SlcpError(f"double-quoted value {text} has an escape, which is not supported")
        return text[1:-1]
    return text


def _flow_fields(body, where):
    fields, pos = {}, 0
    while pos < len(body):
        m = FIELD.match(body, pos)
        if not m or m.end() == pos:
            raise SlcpError(f"{where}: cannot read {{{body}}}")
        fields[m.group("key")] = m.group("val")
        pos = m.end()
    return fields


def read_configuration(slcp):
    """The `configuration:` entries of an .slcp: a list of (name, value, condition)."""
    entries, current, inside = [], None, False
    with open(slcp, encoding="utf-8") as f:
        lines = f.read().splitlines()
    for n, raw in enumerate(lines, 1):
        where = f"{slcp}:{n}"
        line = raw.split(" #", 1)[0].rstrip() if not raw.lstrip().startswith("#") else ""
        if not line:
            continue
        if not line[0].isspace() and not line.startswith("-"):
            inside = line.split(":", 1)[0] == "configuration"
            if inside and line.split(":", 1)[1].strip():
                raise SlcpError(f"{where}: configuration must be a block list")
            continue
        if not inside:
            continue
        stripped = line.strip()
        m = FLOW.match(stripped)
        if m:
            f = _flow_fields(m.group("body"), where)
            entries.append(f)
            current = None
        elif stripped.startswith("- "):
            key, _, val = stripped[2:].partition(":")
            current = {key.strip(): val.strip()}
            entries.append(current)
        elif current is not None and ":" in stripped:
            key, _, val = stripped.partition(":")
            current[key.strip()] = val.strip()
        else:
            raise SlcpError(f"{where}: cannot read configuration line {stripped!r}")
    out = []
    for e in entries:
        if "name" not in e or "value" not in e:
            raise SlcpError(f"{slcp}: configuration entry without name and value: {e}")
        out.append((_scalar(e["name"]), _scalar(e["value"]), e.get("condition")))
    return out


def fill(text, settings):
    """`text` with every pin region that names a macro in `settings` filled; and
    the names it set."""
    lines = text.split("\n")
    out, used, i = [], set(), 0
    while i < len(lines):
        m = REGION_START.match(lines[i])
        if not m:
            out.append(lines[i])
            i += 1
            continue
        end_re = re.compile(r"^\s*//\s*\[" + re.escape(m.group("tag")) + r"\]\$\s*$")
        j = i + 1
        while j < len(lines) and not end_re.match(lines[j]):
            j += 1
        if j == len(lines):
            out.extend(lines[i:])
            break
        body = lines[i + 1:j]
        macros, order = {}, []
        for line in body:
            d = DEFINE.match(line)
            if d and d.group("name") not in macros:
                order.append(d.group("name"))
                macros[d.group("name")] = (d.group("comment") is None, d.group("value"))
        if not any(name in settings for name in order):
            out.extend(lines[i:j + 1])
            i = j + 1
            continue
        out.append(lines[i])
        for name in order:
            defined, value = macros[name]
            if name in settings:
                value, defined = settings[name], True
                used.add(name)
            if defined:
                out += [f"#ifndef {name}", f"#define {name:<40} {value}", "#endif"]
            else:
                out.append(f"// #define {name:<40} {value}")
        out.append(lines[j])
        i = j + 1
    return "\n".join(out), used


def project_slcp(project):
    slcps = [f for f in os.listdir(project) if f.endswith(".slcp")]
    if len(slcps) != 1:
        raise SlcpError(f"{project}: expected one .slcp, found {len(slcps)}")
    return os.path.join(project, slcps[0])


def run(project, write):
    """Fill one project's headers (or, with write False, report what would
    change). Returns a list of problems."""
    slcp = project_slcp(project)
    entries = read_configuration(slcp)
    settings = {name: value for name, value, _ in entries}
    conditional = {name for name, _, cond in entries if cond}
    cfg = os.path.join(project, "config")
    headers = sorted(f for f in os.listdir(cfg) if f.endswith(".h")) if os.path.isdir(cfg) else []
    problems, used, seen = [], set(), set()
    for h in headers:
        path = os.path.join(cfg, h)
        with open(path, encoding="utf-8", newline="") as f:
            text = f.read()
        for line in text.split("\n"):
            d = DEFINE.match(line)
            if d:
                seen.add(d.group("name"))
        new, set_here = fill(text, settings)
        used |= set_here
        if new != text:
            if write:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(new)
            else:
                problems.append(f"{path}: pin settings from {os.path.basename(slcp)} not applied (run slc_pins.py apply)")
    for name in sorted(used & conditional):
        problems.append(f"{slcp}: pin setting {name} carries a condition; a pin belongs to the board")
    for name in sorted(set(settings) - seen - conditional):
        problems.append(f"{slcp}: configuration names {name}, which no header in config/ defines")
    return problems


def self_test():
    failures = []

    def expect(label, ok):
        print(("ok   " if ok else "FAIL ") + label)
        if not ok:
            failures.append(label)

    header = "\n".join([
        "// <<< sl:start pin_tool >>>",
        "// <eusart signal=TX,RX> SL_X",
        "// $[EUSART_SL_X]",
        '#warning "IO Stream EUSART peripheral not configured"',
        "// #define SL_X_PERIPHERAL      EUSART0",
        "// #define SL_X_TX_PORT         gpioPortA",
        "// #define SL_X_TX_PIN          5",
        "// #define SL_X_RX_PIN          6",
        "// [EUSART_SL_X]$",
        "// $[GPIO_SL_Y]",
        "// TODO #warning \"pin not configured\"",
        " #define SL_Y_PORT       SL_GPIO_PORT_C",
        " #define SL_Y_PIN        2",
        "// [GPIO_SL_Y]$",
        "// $[GPIO_SL_Z]",
        "#warning \"Z not configured\"",
        "// #define SL_Z_PIN 1",
        "// [GPIO_SL_Z]$",
        "// <<< sl:end pin_tool >>>",
        "#define SL_X_BAUDRATE 115200",
        "",
    ])
    settings = {"SL_X_PERIPHERAL": "EUSART1", "SL_X_TX_PORT": "SL_GPIO_PORT_A", "SL_X_TX_PIN": "8",
                "SL_Y_PORT": "SL_GPIO_PORT_D"}
    new, used = fill(header, settings)
    expect("a named macro gets its value, guarded",
           "#ifndef SL_X_TX_PIN\n#define SL_X_TX_PIN" in new and re.search(r"#define SL_X_TX_PIN +8\n#endif", new))
    expect("the region's #warning goes", "peripheral not configured" not in new and "TODO #warning" not in new)
    expect("an unnamed macro stays commented out", re.search(r"^// #define SL_X_RX_PIN +6$", new, re.M))
    expect("a macro slc defined keeps its value", re.search(r"#define SL_Y_PIN +2\n#endif", new))
    expect("and a named one replaces slc's", re.search(r"#define SL_Y_PORT +SL_GPIO_PORT_D\n", new) and "SL_GPIO_PORT_C" not in new)
    expect("a region the slcp does not name is left alone", '#warning "Z not configured"\n// #define SL_Z_PIN 1' in new)
    expect("text outside the regions is untouched", new.endswith("#define SL_X_BAUDRATE 115200\n"))
    expect("it reports what it set", used == set(settings))
    expect("applying twice changes nothing", fill(new, settings)[0] == new)

    with tempfile.TemporaryDirectory() as tmp:
        proj = os.path.join(tmp, "p")
        os.makedirs(os.path.join(proj, "config"))
        slcp = os.path.join(proj, "p.slcp")
        with open(slcp, "w") as f:
            f.write("project_name: p\nconfiguration:\n"
                    "- {name: SL_X_PERIPHERAL, value: EUSART1}\n"
                    "- {name: SL_X_TX_PORT, value: 'SL_GPIO_PORT_A'}\n"
                    "- condition: [some_component]\n  name: SL_OS_HOOKS\n  value: '1'\n"
                    "- {name: SL_X_BAUDRATE, value: 115200}\n"
                    "ui_hints: {}\n")
        expect("both entry forms are read", read_configuration(slcp) == [
            ("SL_X_PERIPHERAL", "EUSART1", None), ("SL_X_TX_PORT", "SL_GPIO_PORT_A", None),
            ("SL_OS_HOOKS", "1", "[some_component]"), ("SL_X_BAUDRATE", "115200", None)])
        hpath = os.path.join(proj, "config", "x.h")
        with open(hpath, "w") as f:
            f.write(header)
        expect("check fails before apply", any("not applied" in p for p in run(proj, write=False)))
        expect("apply reports nothing left", run(proj, write=True) == [])
        expect("and check then passes", run(proj, write=False) == [])
        with open(slcp, "a") as f:
            f.write("configuration:\n- {name: SL_X_TX_PNI, value: 8}\n")
        expect("an entry no header defines fails",
               any("SL_X_TX_PNI, which no header" in p for p in run(proj, write=False)))
        with open(slcp, "w") as f:
            f.write("configuration:\n- condition: [c]\n  name: SL_X_TX_PIN\n  value: 8\n")
        with open(hpath, "w") as f:
            f.write(header)
        expect("a pin entry with a condition fails", any("carries a condition" in p for p in run(proj, write=True)))
        with open(slcp, "w") as f:
            f.write("configuration:\n- {name: SL_X_ID, value: \"{'a',0x20,2}\"}\n")
        expect("a double-quoted value without escapes is read",
               read_configuration(slcp) == [("SL_X_ID", "{'a',0x20,2}", None)])
        with open(slcp, "w") as f:
            f.write('configuration:\n- {name: SL_X_TX_PIN, value: "8\\t"}\n')
        try:
            read_configuration(slcp)
            expect("a double-quoted value with an escape is refused", False)
        except SlcpError:
            expect("a double-quoted value with an escape is refused", True)

    print(f"slc_pins self-test: {len(failures)} failure(s)")
    return 1 if failures else 0


def main(argv):
    if argv[1:] == ["--self-test"]:
        return self_test()
    if len(argv) < 3 or argv[1] not in ("apply", "check"):
        print("usage: slc_pins.py apply|check <project dir>... | --self-test", file=sys.stderr)
        return 2
    problems = []
    for project in argv[2:]:
        try:
            problems += run(project, write=argv[1] == "apply")
        except (OSError, SlcpError) as e:
            problems.append(str(e))
    for p in problems:
        print(f"slc_pins: {p}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
