#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Build and inspect application bundles (TheoryOfOps.md 6.3; the format is
firmware/core/ota/bundle.h).

    python3 firmware/python/tools/bundle.py build envsensor --apps packs/demo/apps [--source] [--version 0.2.0] [--out DIR]
    python3 firmware/python/tools/bundle.py build <app> --apps <pack>/apps --fragment <pack's data-model fragment>
    python3 firmware/python/tools/bundle.py show envsensor-0.2.0.fpk

A bundle holds everything an application runs with, so a rollback restores code
and libraries that belong together:

  - every file in the application's folder, <apps>/<app>/: .py modules, app.json (the node
    reads its "networks"), and any other file (JSON, CBOR, CSV, binary) as data
    the application open()s; but not tests/, the application's laptop tests
    (`nodescale app test`), which never run on a node;
  - the libraries app.json's "lib" names from firmware/python/lib/, as lib/<name>;
  - the generated nodescale_features modules the application imports, as
    lib/nodescale_features/: the committed ones (python/gen/nodescale_features, whose
    owners.json says which pack owns each, so building from them needs no
    shared/), or, for a pack that has none committed, generated from shared/
    and the pack's data-model fragment (--fragment, its pack.yaml's
    dataModel.fragment), which the pack keeps outside the framework, with the
    constants the application's sources cannot reach made private
    (used_names(), strip_unused());
  - a module for each set the application declares itself, in sets/<name>.json
    (the format is shared/spec/set_v1.py, linked here as tools/set_v1.py): the
    node registers the set from it and the gateway learns it at upload, so an
    application adds its own readings with no change to shared/. The
    declaration itself stays out of the bundle;
  - spec.cbor, the display hints for its sets (label, unit, range, alarm bits),
    compiled from the application's spec.json and checked against the sets the
    bundle carries. The format is shared/spec/spec_v1.py (linked here as
    tools/spec_v1.py); the node does not read it, the gateway does.

app.json's "pack" names the application's pack: the bundle header carries it,
the node reports it (app.pack), and the gateway reads the node's feature-set
keys in that pack's namespace beside the core's (TheoryOfOps.md 5.3). With no
"pack", it is the application's own name, so each application's data is its own;
"pack": null builds a bundle with none. An application imports only the core's
sets and its own pack's. Its "core" lists the core's
sets it needs enabled; the node enables them while it runs. Its "networks"
lists the meshes it supports; a node on another reports it (app.wrongNet).

An application may carry a safe hold (AppPartitions.md 10.4): its hold/
directory, run from RAM when the application cannot run, with nothing of the
application on its path. So it is self-contained: app.json's "hold" names what
it takes beside its own files, {"modules": [the application's modules],
"lib": [python/lib's drivers]}, carried as hold/<name>, and the nodescale_features
modules its code imports go in hold/nodescale_features/.

.py modules are compiled to .mpy with mpy-cross (8.2) unless --source. main.py
must stay source, since the VM runs it as a file: with bytecode, main.py's code is
compiled as app_main.mpy and main.py becomes `import app_main` (the hold's
main.py likewise, inside hold/).

The compiler is PyPI's mpy-cross package when this Python has it at the pinned
version (MPY_CROSS_PYPI, in tools/requirements.txt): it gives byte-identical
output (tests/test_mpy_cross_parity.py) and needs no C toolchain. Otherwise it
is the vendored MicroPython's, built with make on first use.
NODESCALE_MPY_CROSS=vendored or =pypi picks one and fails if it is unavailable.
"""

import argparse
import ast
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PYTHON = os.path.normpath(os.path.join(HERE, ".."))
FIRMWARE = os.path.normpath(os.path.join(PYTHON, ".."))
APPS = os.path.join(PYTHON, "apps")
LIB = os.path.join(PYTHON, "lib")
#: The package of the generated feature-set modules, as an application imports it.
FEATURES = "nodescale_features"
GEN = os.path.join(PYTHON, "gen", FEATURES)
MPY_CROSS_DIR = os.path.join(FIRMWARE, "micropython", "mpy-cross")
MPY_CROSS = os.path.join(MPY_CROSS_DIR, "build", "mpy-cross")
# The PyPI build of the vendored MicroPython's mpy-cross (v1.29.0); the plain
# 1.29.0 release does not exist there.
MPY_CROSS_PYPI = "1.29.0.post2"
#: The main SoC's native architecture, which a module with native code is compiled for.
MPY_ARCH = "armv7emsp"

SHARED = os.path.join(FIRMWARE, "..", "shared")
SPEC_JSON = "spec.json"
SPEC_CBOR = "spec.cbor"
SETS_DIR = "sets/"
#: An application's laptop tests: in its folder, never in its bundle.
TESTS_DIR = "tests"

# The limits are shared/spec/bundle_limits.py's, read through the link beside this file,
# so this tool, the gateway and `nodescale app check` refuse the same bundles.
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bundle_limits as limits  # noqa: E402

MAGIC = limits.MAGIC
HASH_LEN = limits.HASH_LEN
HEADER_MAX = limits.HEADER_MAX
SIG_P256 = limits.SIG_P256  # "sig": an ECDSA P-256 signature of the hash, r then s
SIG_LEN = limits.SIG_LEN    # its length after the hash
MAX_FILES = limits.MAX_FILES
PATH_MAX = limits.PATH_MAX
SEGMENT = limits.SEGMENT
PACK = limits.PACK          # bundle.h's "pack"
SET_NAME = limits.SET_NAME  # and each of its "core"
CORE_MAX = limits.CORE_MAX
NETWORKS = ("wisun", "thread")                # app.json's "networks", as net_core_name() names them
SLOT_PAGE = limits.SLOT_PAGE    # the image slot, where a bundle is staged and installed
SLOT_PAGES = limits.SLOT_PAGES
BIN_MAX = limits.BIN_MAX        # a board's image is fetched on its own (data_fetch.h)


# ------------------------------------------------------------------ CBOR

def _head(major, n):
    if n < 24:
        return bytes([major << 5 | n])
    for ai, fmt in ((24, ">B"), (25, ">H"), (26, ">I"), (27, ">Q")):
        if n < 1 << (8 * struct.calcsize(fmt)):
            return bytes([major << 5 | ai]) + struct.pack(fmt, n)
    raise ValueError(n)


def cbor(value):
    """The subset a bundle header needs: unsigned ints, text, lists, dicts."""
    if isinstance(value, bool) or value is None:
        raise TypeError(value)
    if isinstance(value, int):
        if value < 0:
            raise ValueError(value)
        return _head(0, value)
    if isinstance(value, str):
        b = value.encode()
        return _head(3, len(b)) + b
    if isinstance(value, (list, tuple)):
        return _head(4, len(value)) + b"".join(cbor(v) for v in value)
    if isinstance(value, dict):
        return _head(5, len(value)) + b"".join(cbor(k) + cbor(v) for k, v in value.items())
    raise TypeError(value)


def uncbor(data, i=0):
    """Decode what cbor() encodes; returns (value, next index)."""
    ib = data[i]
    major, ai = ib >> 5, ib & 31
    i += 1
    if ai < 24:
        n = ai
    else:
        size = {24: 1, 25: 2, 26: 4, 27: 8}[ai]
        n = int.from_bytes(data[i:i + size], "big")
        i += size
    if major == 0:
        return n, i
    if major == 3:
        return data[i:i + n].decode(), i + n
    if major == 4:
        out = []
        for _ in range(n):
            v, i = uncbor(data, i)
            out.append(v)
        return out, i
    if major == 5:
        out = {}
        for _ in range(n):
            k, i = uncbor(data, i)
            out[k], i = uncbor(data, i)
        return out, i
    raise ValueError("unsupported CBOR major type %d" % major)


# ---------------------------------------------------------------- build

path_ok = limits.path_ok


def _pypi_mpy_cross():
    """PyPI's mpy-cross binary at the pinned version, or None."""
    try:
        from importlib.metadata import PackageNotFoundError, version
        if version("mpy-cross") != MPY_CROSS_PYPI:
            return None
        import mpy_cross as pypi
    except (ImportError, PackageNotFoundError, SystemExit):
        return None
    pypi.fix_perms()
    return pypi.mpy_cross


def _vendored_mpy_cross():
    """The vendored MicroPython's mpy-cross, built on first use."""
    if not os.path.exists(MPY_CROSS):
        subprocess.run(["make", "-C", MPY_CROSS_DIR], check=True, capture_output=True)
    return MPY_CROSS


def compiler():
    """The mpy-cross binary this build uses (see the module docstring)."""
    choice = os.environ.get("NODESCALE_MPY_CROSS", "")
    if choice not in ("", "pypi", "vendored"):
        raise SystemExit("NODESCALE_MPY_CROSS=%r: expected pypi or vendored" % choice)
    if choice != "vendored":
        found = _pypi_mpy_cross()
        if found:
            return found
        if choice == "pypi":
            raise SystemExit("NODESCALE_MPY_CROSS=pypi: mpy-cross==%s is not installed for %s"
                             % (MPY_CROSS_PYPI, sys.executable))
    return _vendored_mpy_cross()


def mpy_cross(src, name, shown=None):
    """Compile @p src (the text of a module) to .mpy bytes; @p name is the file
    name tracebacks show, and @p shown (default @p name) the one a refusal names."""
    binary = compiler()
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, os.path.basename(name))
        with open(path, "w") as f:
            f.write(src)
        out = path[:-3] + ".mpy"
        # The main SoC's native architecture, so @micropython.native, @viper and
        # @asm_thumb compile; a module without them stays plain bytecode.
        done = subprocess.run([binary, "-march=" + MPY_ARCH, "-s", name, "-o", out, path],
                              capture_output=True, text=True)
        if done.returncode != 0:
            # mpy-cross names the file and the line; say it as a refusal, naming the source.
            shown = shown or name
            lines = [ln.strip().replace(path, shown).replace(name, shown)
                     for ln in (done.stderr or done.stdout).splitlines()
                     if ln.strip() and not ln.startswith("Traceback")]
            raise SystemExit("%s does not compile: %s"
                             % (shown, "; ".join(lines) or "mpy-cross exit %d" % done.returncode))
        with open(out, "rb") as f:
            return f.read()


def mpy_version(mpy):
    """What a node must load to run this .mpy, as the bundle's "mpy" says it:
    the format version, and for a file with native code the header's feature
    byte (its architecture and native sub-version) in the next byte up."""
    if len(mpy) < 4 or mpy[0] != ord("M"):
        raise ValueError("not a .mpy file")
    return mpy[1] | (mpy[2] << 8)


def imported_features(sources, package=FEATURES):
    """The modules of @p package (nodescale_features) the application's code imports."""
    names = set()
    for src in sources:
        for m in re.finditer(r"^[ \t]*from[ \t]+%s[ \t]+import[ \t]+(\([^)]*\)|[^\n#]+)" % package, src, re.M):
            for n in m.group(1).strip("()").split(","):
                n = n.split()[0] if n.split() else ""
                if n:
                    names.add(n)
        names.update(re.findall(r"^[ \t]*import[ \t]+%s\.(\w+)" % package, src, re.M))
    return sorted(names)


def _model():
    if not os.path.exists(os.path.join(SHARED, "features_desc.py")):
        return None
    sys.path.insert(0, os.path.normpath(SHARED))
    import features_desc
    return features_desc


def use_fragment(path):
    """Add a pack's data-model fragment to the model this tool reads, so an application of
    that pack can import the pack's sets when none of their modules is committed.

    *path* is the fragment's file (a pack's ``dataModel.fragment``). Call it before anything
    reads the data model: features_desc refuses a fragment registered after its first use.
    """
    fd = _model()
    if fd is None:
        raise SystemExit("--fragment %s: there is no shared/ data model to add it to" % path)
    fd.register_fragment(fd.load_fragment_file(os.path.abspath(path)))


def _owners():
    """{set name: {"pack", "key"}} for the committed modules (tools/set_owners.py)."""
    with open(os.path.join(GEN, "owners.json")) as f:
        return json.load(f)


def feature_module(name, pack):
    """The source of nodescale_features/<name>.py, a set of the core's or of
    @p pack: the committed module, whose owner the index records, else one
    generated from shared/ (which a set with no committed module needs)."""
    owner = _owners().get(name, {}).get("pack")
    registry = None
    if owner is None:
        fd = _model()
        if fd is None:
            raise SystemExit("imports nodescale_features.%s: no committed module, and no shared/ "
                             "data model to generate one from" % name)
        registry = fd.get_registry()
        if name not in registry.features:
            raise SystemExit("imports nodescale_features.%s: no such feature set in shared/" % name)
        owner = registry.pack_of(name)
    if owner not in ("core", pack):
        raise SystemExit("imports nodescale_features.%s, a set of the %s pack; app.json's pack is %r"
                         % (name, owner, pack))
    if registry is None:
        with open(os.path.join(GEN, name + ".py"), "rb") as f:
            return f.read()
    from feature_codegen import FeatureCodegen   # beside features_desc, on the path _model() set
    return FeatureCodegen(registry).generate_mpy_module(registry.features[name]).encode()


def _set_codec():
    """shared/spec/set_v1.py, through the link beside this file (as _spec_codec)."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import set_v1
    return set_v1


def declared_sets(files, pack):
    """{set name: module source} for the sets/<name>.json declarations in *files*, which
    this removes from *files*: the bundle carries the module, not the declaration."""
    codec = _set_codec()
    owners = _owners()
    declared, keys = {}, {}
    for path, src in list(files):
        if not path.startswith(SETS_DIR):
            continue
        name, ext = os.path.splitext(path[len(SETS_DIR):])
        if ext != ".json" or "/" in name:
            raise SystemExit("%s: sets/ holds only <name>.json declarations" % path)
        files.remove((path, src))
        with open(src, encoding="utf-8") as f:
            try:
                decl = codec.from_json(name, f.read())
            except codec.DeclarationError as e:
                raise SystemExit("%s: %s" % (path, e))
        if name in owners:
            raise SystemExit("%s: %s is a set of the %s pack; a set name is unique across "
                             "every pack" % (path, name, owners[name]["pack"]))
        for other, facts in owners.items():
            if facts["pack"] == pack and facts["key"] == decl["key"]:
                raise SystemExit("%s: key %d is the %s pack's set %s" % (path, decl["key"], pack, other))
        if decl["key"] in keys:
            raise SystemExit("%s: key %d is also sets/%s.json's" % (path, decl["key"], keys[decl["key"]]))
        keys[decl["key"]] = name
        declared[name] = codec.module_source(name, decl, path).encode()
    return declared


def log_calls(source, path="<source>"):
    """The nodescale.sys.log calls in a module: [(line, format or None)].

    A record names its format by a hash of the string, and the gateway learns
    the strings from the bundle's literals at upload (its node_log
    dictionary). So a format must be a string literal: an f-string, a
    variable or an expression makes a format the gateway never saw, and the
    record shows only its token. ``None`` marks such a call. A call is
    ``<x>.log(level, fmt, ...)`` where ``<x>`` is ``sys`` (``from nodescale
    import sys``) or ``nodescale.sys``.
    """
    import ast

    calls = []
    for node in ast.walk(ast.parse(source, path)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "log"):
            continue
        owner = node.func.value
        named_sys = (isinstance(owner, ast.Name) and owner.id == "sys") or (
            isinstance(owner, ast.Attribute) and owner.attr == "sys"
            and isinstance(owner.value, ast.Name) and owner.value.id == "nodescale")
        if not named_sys or len(node.args) < 2:
            continue
        fmt = node.args[1]
        literal = isinstance(fmt, ast.Constant) and isinstance(fmt.value, str)
        calls.append((node.lineno, fmt.value if literal else None))
    return calls


def warn_log_formats(files):
    """Warn, for each nodescale.sys.log call whose format is not a literal."""
    for path, src in files:
        if not path.endswith(".py") or isinstance(src, bytes):
            continue
        with open(src) as f:
            text = f.read()
        try:
            calls = log_calls(text, src)
        except SyntaxError:
            continue  # the compile reports it, with its line
        for line, fmt in calls:
            if fmt is None:
                sys.stderr.write("warning: %s:%d: nodescale.sys.log's format is not a string literal, "
                                 "so the gateway cannot decode its records; pass the values as "
                                 "arguments\n" % (src, line))


HOLD = "hold/"

# A feature set's module declares every property key and constant of its
# set, and an application uses a few. On the node a public constant is a
# global of the module, a dictionary entry and an interned name held from
# load; a private one (a leading _) is folded in at compile time and holds
# nothing. So the bundle makes private each one the sources it carries cannot
# reach. What they reach is read from them, never listed by hand: a name they
# spell (in code, or in a string a table looks it up by), the upper case of
# any name-like string of theirs (a lookup by n.upper()), and every name
# under a prefix one of their strings spells ending in "_" (a lookup by
# "PREFIX_" + n, or dir() filtered by it). The module's head (NAME, KEY,
# SCHEMA, which the core reads) is never touched.
_PROPERTY_KEYS = "\n# Property keys\n"
_CONST = re.compile(r"^([A-Z][A-Z0-9_]*)(\s*=\s*const\()", re.M)


def used_names(sources):
    """(names, prefixes): the feature-set constants @p sources can reach."""
    names, strings = set(), set()
    for src in sources:
        names.update(re.findall(r"\b[A-Z][A-Z0-9_]*\b", src))
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue  # the compile step refuses it, naming its file and line
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                strings.add(node.value)
    names.update(t.upper() for t in strings if t.isidentifier())
    prefixes = tuple(sorted(t for t in strings if t.isidentifier() and t.endswith("_") and t.isupper()))
    return names, prefixes


def strip_unused(module, used):
    """A nodescale_features module's source, its constants after the head made
    private where @p used (used_names()) does not reach them."""
    names, prefixes = used
    head, keys, body = module.partition(_PROPERTY_KEYS)
    if not keys:
        return module

    def private(m):
        n = m.group(1)
        return m.group(0) if n in names or n.startswith(prefixes) else "_" + m.group(0)
    return head + keys + _CONST.sub(private, body)


def _features(files, prefix, pack, declared, carried=()):
    """The nodescale_features modules under @p prefix for the .py sources among
    @p files: each set they import, and each of @p carried (the sets the
    application declares, which the node registers whether or not its code
    imports them). A set in @p declared takes the module made from its
    declaration."""
    sources = [open(src).read() for path, src in files if path.endswith(".py") and not isinstance(src, bytes)]
    names = set(imported_features(sources)) | set(carried)
    if not names:
        return []
    used = used_names(sources)
    out = [(prefix + FEATURES + "/__init__.py", os.path.join(GEN, "__init__.py"))]
    for name in sorted(names):
        body = declared[name] if name in declared else feature_module(name, pack)
        out.append((prefix + FEATURES + "/%s.py" % name, strip_unused(body.decode(), used).encode()))
    return out


def collect(app, substitutes, apps=APPS):
    """[(path in the bundle, source path or bytes)] and app.json."""
    app_dir = os.path.join(apps, app)
    with open(os.path.join(app_dir, "app.json")) as f:
        meta = json.load(f)
    if meta.get("name") != app:
        raise SystemExit("app.json names %r, not %r" % (meta.get("name"), app))
    # An application's data is namespaced by its own name unless app.json names
    # a pack: the node keeps a pack's NV apart and drops another pack's sets,
    # and the gateway reads a node's keys in its pack. "pack": null opts out
    # (no pack: the namespace every packless bundle shares).
    if "pack" not in meta:
        meta = dict(meta, pack=app)
    pack = meta.get("pack")
    if pack is not None and not PACK.match(pack):
        raise SystemExit("app.json's pack %r: [a-z0-9_], 1 to 23 characters" % pack)
    core = meta.get("core", [])
    if len(core) > CORE_MAX or not all(isinstance(n, str) and SET_NAME.match(n) for n in core):
        raise SystemExit("app.json's core: up to %d set names, [a-z0-9_], 1 to 15 characters" % CORE_MAX)
    nets = meta.get("networks", [])
    if not isinstance(nets, list) or not all(n in NETWORKS for n in nets):
        raise SystemExit("app.json's networks: a list of %s" % ", ".join(NETWORKS))
    files = []
    for root, dirs, names in os.walk(app_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d != "__pycache__"
                         and not (root == app_dir and d == TESTS_DIR))
        for n in sorted(names):
            if n.startswith("."):
                continue
            src = os.path.join(root, n)
            if n.lower().endswith(".bin") and os.path.getsize(src) > BIN_MAX:
                raise SystemExit("%s is %d bytes: a board's firmware image does not ride in a bundle, "
                                 "where the installer keeps it twice in LittleFS; upload it to the "
                                 "gateway's firmware library and fetch it from there "
                                 "(FirmwareUpdate.md section 9)" % (os.path.relpath(src, app_dir), os.path.getsize(src)))
            files.append((os.path.relpath(src, app_dir).replace(os.sep, "/"), src))
    for lib in meta.get("lib", []):
        files.append(("lib/" + lib, os.path.join(LIB, substitutes.get(lib, lib))))
    declared = declared_sets(files, pack)
    hold = [f for f in files if f[0].startswith(HOLD)]
    files = [f for f in files if not f[0].startswith(HOLD)]
    files += _features(files, "lib/", pack, declared, declared)
    carry = meta.get("hold", {})
    if carry and not hold:
        raise SystemExit("app.json's hold names what hold/ carries, but there is no hold/main.py")
    if hold:
        if not any(path == HOLD + "main.py" for path, _ in hold):
            raise SystemExit("hold/ has no main.py")
        if set(carry) - {"modules", "lib"}:
            raise SystemExit("app.json's hold: {\"modules\": [...], \"lib\": [...]}")
        for name in carry.get("modules", []):
            hold.append((HOLD + name, os.path.join(app_dir, name)))
        for lib in carry.get("lib", []):
            hold.append((HOLD + lib, os.path.join(LIB, substitutes.get(lib, lib))))
        hold += _features(hold, HOLD, pack, declared)
    return meta, files + hold


def _spec_codec():
    """shared/spec/spec_v1.py, through the link beside this file (a copy of firmware/python/
    carries the file itself, so a bundle with a spec builds without shared/)."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import spec_v1
    return spec_v1


def _schema_props(blob):
    """{property key: writable} from a v1 schema blob (firmware/core's dm_schema)."""
    count, name_len = blob[3], blob[4]
    props, at = {}, 5 + name_len
    for _ in range(count):
        key, access, plen = blob[at], blob[at + 2], blob[at + 7]
        props[key] = bool(access & 2)              # PropAccess.WRITE
        at += 8 + plen + 8                         # fixed fields, name, initial value
    return props


def _set_facts(name, body):
    """{property key: writable} for the set module *body*, or None when it cannot be known here."""
    import ast
    for node in ast.parse(body).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "SCHEMA" for t in node.targets):
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, bytes):
                return _schema_props(node.value.value)
    fd = _model()                                  # a set the core compiles in: SCHEMA = None
    fs = fd.get_registry().features.get(name) if fd is not None else None
    if fs is None:
        return None
    return {p.key: bool(p.access & 2) for p in fs.properties}


def compile_spec(files):
    """Replace the application's spec.json in *files* with spec.cbor, checked against the sets
    the bundle carries; check a spec.cbor it ships as is."""
    paths = [path for path, _ in files]
    if SPEC_JSON in paths and SPEC_CBOR in paths:
        raise SystemExit("ship %s or %s, not both" % (SPEC_JSON, SPEC_CBOR))
    at = next((i for i, (path, _) in enumerate(files) if path in (SPEC_JSON, SPEC_CBOR)), None)
    if at is None:
        return files
    codec = _spec_codec()
    sets = {}
    folder = "lib/%s/" % FEATURES
    for path, src in files:
        if path.startswith(folder) and path != folder + "__init__.py":
            body = src if isinstance(src, bytes) else open(src, "rb").read()
            name = path[len(folder):-3]
            sets[name] = _set_facts(name, body)
    path, src = files[at]
    with open(src, "rb") as f:
        raw = f.read()
    try:
        doc = codec.from_json(raw.decode("utf-8")) if path == SPEC_JSON else codec.decode(raw)
        codec.check(doc, sets)
        data = codec.encode(doc) if path == SPEC_JSON else raw
    except (codec.SpecError, UnicodeDecodeError) as e:
        raise SystemExit("%s: %s" % (path, e))
    return files[:at] + [(SPEC_CBOR, data)] + files[at + 1:]


def _raw_signature(der):
    """r then s, 32 bytes each, from a DER ECDSA signature (the form bundle.h carries)."""
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    r, s = decode_dss_signature(der)
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def assemble(header, bodies, signer=None):
    """The bundle of `header` (without "files") and `bodies` ([(path, bytes)]).

    With a `signer` (sign.py's Signer: a local key, or a KMS), the header names
    the P-256 scheme and the signature of the hash follows it.
    """
    header = dict(header)
    header.pop("sig", None)
    if signer is not None:
        header["sig"] = SIG_P256
    header["files"] = [[path, len(data)] for path, data in bodies]
    h = cbor(header)
    if len(h) > HEADER_MAX:
        raise ValueError("header %d B; the limit is %d" % (len(h), HEADER_MAX))
    blob = MAGIC + struct.pack("<I", len(h)) + h + b"".join(data for _, data in bodies)
    digest = hashlib.sha256(blob).digest()
    blob += digest
    if signer is not None:
        blob += _raw_signature(signer.sign_digest(digest))
    return blob


def sign(blob, signer):
    """The same bundle signed by `signer` (replacing any signature it had)."""
    header, files = read(blob)
    header.pop("files")
    return assemble(header, list(files.items()), signer)


def image_pages(header, bodies):
    """The pages the installer's image of this bundle takes at the slot's top:
    its code and app.json as ROMFS (the core's _romfs.py, as its installer lays it out)
    with a bundle.json of the same length as the one it writes."""
    import _romfs  # the core's frozen ROMFS layout, linked beside this file
    meta = json.dumps({"app": header["app"], "version": header["version"], "hash": "0" * 64,
                       "api": header["api"], "mpy": header.get("mpy", 0), "pack": header.get("pack", ""),
                       "core": header.get("core", []),
                       "crc": {p: 0xFFFFFFFF for p, _ in bodies if not p.startswith(HOLD)}}).encode()
    entries = [(p, len(d), d) for p, d in bodies if not p.startswith(HOLD) and _romfs.in_image(p)]
    size, _ = _romfs.plan(entries + [("bundle.json", len(meta), meta)])
    return -(-size // SLOT_PAGE)


def check_length(field, value, longest):
    """Refuse a @p value of 0 or more than @p longest characters, which a node would refuse
    only when the gateway sent the goal <app>@<version>."""
    if not 1 <= len(value) <= longest:
        raise SystemExit("%s %r is %d characters; a node takes 1 to %d"
                         % (field, value, len(value), longest))


def build(app, source=False, version=None, out_dir=".", substitutes=None, apps=APPS, signer=None,
          check_slot=True):
    """Build @p app's bundle. @p check_slot false skips the slot guard, for a
    bundle that is only read (the gateway's scan of its log formats), never
    one meant for a node: the command line always checks."""
    check_length("app name", app, limits.APP_NAME_MAX)   # before collect, which checks the pack
    meta, files = collect(app, substitutes or {}, apps)
    warn_log_formats(files)
    files = compile_spec(files)
    version = version or meta["version"]
    check_length("version", version, limits.VERSION_MAX)
    bodies = []
    mpy = 0
    for path, src in files:
        if isinstance(src, bytes):
            data = src
        else:
            with open(src, "rb") as f:
                data = f.read()
        if path == "app.json":
            data = json.dumps(dict(meta, version=version)).encode()   # the version the bundle carries
        if path.endswith(".py") and not source:
            if path in ("main.py", HOLD + "main.py"):
                where = path[:-len("main.py")]
                code = mpy_cross(data.decode(), where + "app_main.py", shown=path)
                mpy = max(mpy, mpy_version(code))
                bodies.append((where + "app_main.mpy", code))
                bodies.append((path, b"import app_main\n"))
                continue
            data = mpy_cross(data.decode(), path)
            path = path[:-3] + ".mpy"
            mpy = max(mpy, mpy_version(data))
        bodies.append((path, data))
    for path, _ in bodies:
        if path in ("bundle.json", HOLD + "hold.json", HOLD + "hold.tmp"):
            raise SystemExit("%s is the installer's own; rename the application's" % path)
        if not path_ok(path):
            raise SystemExit("cannot carry %r: paths are [A-Za-z0-9_.-] segments" % path)
    if len(bodies) > MAX_FILES:
        raise SystemExit("%d files; a bundle holds %d" % (len(bodies), MAX_FILES))

    header = {"app": app, "version": version, "api": int(meta["api"])}
    if mpy:
        header["mpy"] = mpy
    if "trial" in meta:
        header["trial"] = int(meta["trial"])
    if meta.get("pack"):
        header["pack"] = meta["pack"]
    if meta.get("core"):
        header["core"] = list(meta["core"])
    try:
        blob = assemble(header, bodies, signer)
    except ValueError as e:
        raise SystemExit(str(e)) from None
    image = image_pages(header, bodies)
    staged = -(-len(blob) // SLOT_PAGE)
    if check_slot and 2 * image + staged > SLOT_PAGES:
        raise SystemExit("its image takes %d pages and the bundle %d staged: the slot's %d pages leave no room to "
                         "keep a same-size predecessor as the rollback copy (2 x %d + %d > %d), and the node "
                         "would refuse it (slot_plan.h)" % (image, staged, SLOT_PAGES, image, staged, SLOT_PAGES))
    header["files"] = [[path, len(data)] for path, data in bodies]
    if signer is not None:
        header["sig"] = SIG_P256
    out = os.path.join(out_dir, "%s-%s.fpk" % (app, version))
    with open(out, "wb") as f:
        f.write(blob)
    return out, header, blob


# ----------------------------------------------------------------- read

def hash_at(blob, header):
    """Where `blob`'s hash is: after the header and the files."""
    (hlen,) = struct.unpack("<I", blob[4:8])
    return 8 + hlen + sum(n for _, n in header["files"])


def read(blob, site_key=None):
    """(header, {path: bytes}); raises ValueError on a bad bundle.

    With `site_key` (a cryptography P-256 public key) the signature is checked
    too, and an unsigned bundle is refused; without one it is not checked.
    """
    if blob[:4] != MAGIC or len(blob) < 8 + HASH_LEN:
        raise ValueError("not a bundle")
    (hlen,) = struct.unpack("<I", blob[4:8])
    try:
        header, end = uncbor(blob, 8)
    except (IndexError, ValueError, KeyError):
        raise ValueError("bad header") from None
    if end != 8 + hlen or not isinstance(header, dict) or not isinstance(header.get("files"), list):
        raise ValueError("bad header")
    scheme = header.get("sig", 0)
    if scheme not in (0, SIG_P256):
        raise ValueError("an unknown signature scheme")
    at = hash_at(blob, header)
    sig_len = SIG_LEN if scheme == SIG_P256 else 0
    if at + HASH_LEN + sig_len != len(blob):
        raise ValueError("sizes do not add up")
    digest = hashlib.sha256(blob[:at]).digest()
    if digest != blob[at:at + HASH_LEN]:
        raise ValueError("hash mismatch")
    if site_key is not None:
        if not sig_len:
            raise ValueError("unsigned")
        if not verify_signature(site_key, digest, blob[at + HASH_LEN:]):
            raise ValueError("bad signature")
    files = {}
    pos = 8 + hlen
    for path, n in header["files"]:
        files[path] = blob[pos:pos + n]
        pos += n
    return header, files


def verify_signature(site_key, digest, raw):
    """Whether `raw` (r then s) signs `digest` by `site_key`."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, utils

    if len(raw) != SIG_LEN:
        return False
    der = utils.encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    try:
        site_key.verify(der, digest, ec.ECDSA(utils.Prehashed(hashes.SHA256())))
    except InvalidSignature:
        return False
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build <app>-<version>.fpk")
    b.add_argument("app")
    b.add_argument("--source", action="store_true", help="ship .py source, not .mpy")
    b.add_argument("--version", help="override app.json's version (test builds)")
    b.add_argument("--out", default=".", help="output directory")
    b.add_argument("--apps", default=APPS, help="where the application directories are (default: python/apps)")
    b.add_argument("--substitute", action="append", default=[], metavar="LIB=REPLACEMENT",
                   help="carry python/lib/REPLACEMENT as lib/LIB, e.g. sht4x.py=sht4x_sim.py")
    b.add_argument("--fragment", action="append", default=[], metavar="PATH",
                   help="a pack's data-model fragment, for the pack's sets (repeatable)")
    b.add_argument("--sign", metavar="KEY", help="sign it with this key (a PEM path, or local:<path>; sign.py's signers)")
    s = sub.add_parser("show", help="verify a bundle and list what it holds")
    s.add_argument("file")
    s.add_argument("--site-key", metavar="PEM", help="also check its signature against this public key")
    args = ap.parse_args()

    if args.cmd == "build":
        for path in args.fragment:
            use_fragment(path)
        subs = dict(x.split("=", 1) for x in args.substitute)
        signer = None
        if args.sign:
            from sign import make_signer

            signer = make_signer(args.sign)
        out, header, blob = build(args.app, args.source, args.version, args.out, subs, args.apps, signer)
        at = hash_at(blob, header)
        print("%s: %d B, %d files, hash %s%s" % (out, len(blob), len(header["files"]),
                                                  blob[at:at + HASH_LEN].hex()[:16],
                                                  ", signed" if signer else ""))
        return 0
    with open(args.file, "rb") as f:
        blob = f.read()
    site_key = None
    if args.site_key:
        from cryptography.hazmat.primitives import serialization

        with open(args.site_key, "rb") as f:
            site_key = serialization.load_pem_public_key(f.read())
    try:
        header, files = read(blob, site_key)
    except ValueError as e:
        print("%s: %s" % (args.file, e))
        return 1
    at = hash_at(blob, header)
    print("%s %s: pack %s, core sets %s, api %d, mpy %s, trial %s s, %d B, hash %s, %s" % (
        header["app"], header["version"], header.get("pack") or "none",
        ",".join(header.get("core", [])) or "none", header["api"],
        header.get("mpy") or "none",
        header.get("trial", limits.TRIAL_DEFAULT_S), len(blob), blob[at:at + HASH_LEN].hex()[:16],
        ("signature checked" if site_key else "signed") if header.get("sig") else "unsigned"))
    for path, data in files.items():
        print("  %6d  %s" % (len(data), path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
