# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``nodescale app check``: find what would stop an application before it reaches a gateway.

It reports every problem it finds, not only the first:

1. ``app.json``, each ``sets/<name>.json`` and ``spec.json`` against their JSON Schemas
   (``nodescale app schema app|set|spec`` prints them), then against the codecs' own rules
   (``set_v1``, ``spec_v1``).
2. The API floor: ``app.json``'s ``api`` may not be newer than the newest core this SDK knows.
3. A real build, into a temporary folder: every module compiled by ``mpy-cross``, and every
   limit the node holds a bundle to (``bundle_limits``, the same file the bundle tool and the
   gateway read), including the bundle's total, its code against an application partition and
   the eight sets one application may declare.
4. Property keys against what the application shipped before: a property key is the wire
   identity of a reading, so a twin's history, an alarm and a stored desired value follow the
   key. When a key's name or type changes, old data is read as a different property. The
   earlier keys come from ``--previous BUNDLE``, an earlier bundle of the same application,
   and from the application's own build history, ``.nodescale-keys.json``, which
   ``nodescale app build`` keeps beside ``app.json``. Commit that file with the application.
   A key may be added or dropped, but never renamed or retyped. To reuse a key on purpose,
   delete its entry from the history and say so to whoever holds its data.

Nothing here needs more than the standard library and the bundle tool this package carries.
The schemas are built from the codecs' and the limits' own constants, so they cannot drift
from what the tool enforces. ``validate`` covers the JSON Schema keywords those schemas use.
"""

from __future__ import annotations

import ast
import json
import os
import re
import tempfile
from dataclasses import dataclass
from types import ModuleType
from typing import Any

from . import API_VERSION, __version__

HISTORY = ".nodescale-keys.json"
HISTORY_FORMAT = 1
DRAFT = "https://json-schema.org/draft/2020-12/schema"


@dataclass(frozen=True)
class Problem:
    where: str
    reason: str

    def __str__(self) -> str:
        return "%s: %s" % (self.where, self.reason)


# ------------------------------------------------------------------ the codecs


@dataclass(frozen=True)
class Codecs:
    """The modules beside the bundle tool, which put its folder on sys.path when it loads."""

    tool: ModuleType
    limits: ModuleType
    set_v1: ModuleType
    spec_v1: ModuleType
    mpy_tables: ModuleType


def codecs(tool: ModuleType) -> Codecs:
    import bundle_limits
    import mpy_tables
    import set_v1
    import spec_v1

    return Codecs(tool, bundle_limits, set_v1, spec_v1, mpy_tables)


# ------------------------------------------------------------------ the schemas


def schemas(c: Codecs) -> dict[str, dict[str, Any]]:
    """The JSON Schemas of ``app.json``, ``sets/<name>.json`` and ``spec.json``."""
    lim, sv, sp = c.limits, c.set_v1, c.spec_v1
    app = {
        "$schema": DRAFT,
        "title": "A NodeScale application's app.json",
        "type": "object",
        "required": ["name", "version", "api"],
        "additionalProperties": False,
        "properties": {
            "name": {"type": "string", "pattern": lim.APP_NAME.pattern, "description": "the folder's name"},
            "version": {"type": "string", "pattern": lim.VERSION.pattern},
            "api": {"type": "integer", "minimum": 1, "description": "the oldest core API it runs on"},
            "pack": {"type": ["string", "null"], "pattern": lim.PACK.pattern},
            "networks": {"type": "array", "items": {"enum": list(c.tool.NETWORKS)}, "uniqueItems": True},
            "lib": {"type": "array", "items": {"type": "string", "pattern": lim.SEGMENT.pattern}},
            "core": {
                "type": "array",
                "maxItems": lim.CORE_MAX,
                "items": {"type": "string", "pattern": lim.SET_NAME.pattern},
            },
            "trial": {"type": "integer", "minimum": lim.TRIAL_MIN_S, "maximum": lim.TRIAL_MAX_S},
        },
    }
    prop = {
        "type": "object",
        "required": ["name", "type", "access"],
        "additionalProperties": False,
        "properties": {
            "name": {"type": "string", "pattern": sv.PROP_NAME.pattern},
            "type": {"enum": list(sv.TYPES)},
            "access": {"enum": list(sv.ACCESS)},
            "change": {"enum": list(sv.CHANGES)},
            "count": {"type": "integer", "minimum": 1, "maximum": 0xFFFF},
            "count_prop": {"type": "string"},
            "init": {"type": ["number", "string"]},
            "description": {"type": "string"},
        },
    }
    a_set = {
        "$schema": DRAFT,
        "title": "A NodeScale application's feature set, sets/<name>.json",
        "type": "object",
        "required": ["key", "props"],
        "additionalProperties": False,
        "properties": {
            "key": {"type": "integer", "minimum": sv.APP_KEYS.start, "maximum": sv.APP_KEYS.stop - 1},
            "description": {"type": "string"},
            "props": {
                "type": "object",
                "minProperties": 1,
                "maxProperties": sv.MAX_PROPERTIES,
                "propertyNames": {"pattern": r"^[1-9][0-9]{0,2}$"},
                "additionalProperties": prop,
            },
            "constants": {
                "type": "object",
                "propertyNames": {"pattern": sv._CONST_NAME.pattern},
                "additionalProperties": {"type": "integer"},
            },
        },
    }
    key = {"pattern": r"^(0|[1-9][0-9]*)$"}
    bits = {
        "type": "object",
        "propertyNames": key,
        "additionalProperties": {
            "type": "object",
            "required": ["label", "severity"],
            "additionalProperties": False,
            "properties": {"label": {"type": "string", "minLength": 1}, "severity": {"enum": sorted(sp.SEVERITIES)}},
        },
    }
    hint = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "label": {"type": "string"},
            "unit": {"type": "string"},
            "help": {"type": "string"},
            "decimals": {"type": "integer", "minimum": 0, "maximum": sp._MAX_DECIMALS},
            "min": {"type": "number"},
            "max": {"type": "number"},
            "enum": {"type": "object", "propertyNames": key, "additionalProperties": {"type": "string", "minLength": 1}},
            "kind": {"enum": sorted(sp.KINDS)},
            "writable": {"type": "boolean"},
            "commission": {"type": "boolean"},
            "bits": bits,
        },
    }
    spec = {
        "$schema": DRAFT,
        "title": "A NodeScale application's display hints, spec.json",
        "type": "object",
        "required": ["v", "sets"],
        "additionalProperties": False,
        "properties": {
            "v": {"const": sp.VERSION},
            "sets": {
                "type": "object",
                "propertyNames": {"pattern": lim.SET_NAME.pattern},
                "additionalProperties": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "label": {"type": "string"},
                        "help": {"type": "string"},
                        "props": {"type": "object", "propertyNames": key, "additionalProperties": hint},
                        "alarms": {
                            "type": "object",
                            "additionalProperties": False,
                            "properties": {
                                **{role: {"type": "integer", "minimum": 1} for role in sp.ALARM_ROLES},
                                "bits": bits,
                            },
                        },
                    },
                },
            },
        },
    }
    return {"app": app, "set": a_set, "spec": spec}


_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def validate(value: Any, schema: dict[str, Any], where: str = "") -> list[str]:  # noqa: C901 -- one rule per keyword
    """Every place *value* breaks *schema*, as ``<path>: <reason>``.

    Covers the keywords ``schemas`` uses: type, enum, const, pattern, minLength, minimum,
    maximum, items, minItems, maxItems, uniqueItems, required, properties,
    additionalProperties, propertyNames, minProperties and maxProperties.
    """
    at = where or "(top)"
    types = schema.get("type")
    if types is not None:
        names = [types] if isinstance(types, str) else types
        if not any(_TYPES[t](value) for t in names):
            return ["%s: %r is not %s" % (at, value, " or ".join(names))]
    out: list[str] = []
    if "enum" in schema and value not in schema["enum"]:
        out.append("%s: %r is not one of %s" % (at, value, ", ".join(map(str, schema["enum"]))))
    if "const" in schema and value != schema["const"]:
        out.append("%s: %r is not %r" % (at, value, schema["const"]))
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            out.append("%s: %r does not match %s" % (at, value, schema["pattern"]))
        if len(value) < schema.get("minLength", 0):
            out.append("%s: is empty" % at)
    if _TYPES["number"](value):
        if "minimum" in schema and value < schema["minimum"]:
            out.append("%s: %r is below %r" % (at, value, schema["minimum"]))
        if "maximum" in schema and value > schema["maximum"]:
            out.append("%s: %r is above %r" % (at, value, schema["maximum"]))
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            out.append("%s: fewer than %d items" % (at, schema["minItems"]))
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            out.append("%s: %d items; at most %d" % (at, len(value), schema["maxItems"]))
        if schema.get("uniqueItems") and len({json.dumps(v, sort_keys=True) for v in value}) != len(value):
            out.append("%s: an item is listed twice" % at)
        if "items" in schema:
            for i, item in enumerate(value):
                out += validate(item, schema["items"], "%s[%d]" % (where, i))
    if isinstance(value, dict):
        for name in schema.get("required", []):
            if name not in value:
                out.append("%s: %s is missing" % (at, name))
        if len(value) < schema.get("minProperties", 0):
            out.append("%s: fewer than %d entries" % (at, schema["minProperties"]))
        if "maxProperties" in schema and len(value) > schema["maxProperties"]:
            out.append("%s: %d entries; at most %d" % (at, len(value), schema["maxProperties"]))
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for name, item in value.items():
            here = "%s.%s" % (where, name) if where else name
            if "propertyNames" in schema and validate(name, schema["propertyNames"], here):
                out.append("%s: the name %r does not match %s" % (here, name, schema["propertyNames"]["pattern"]))
            if name in props:
                out += validate(item, props[name], here)
            elif extra is False:
                out.append("%s: is not a field %s takes" % (here, "the file" if not where else where))
            elif isinstance(extra, dict):
                out += validate(item, extra, here)
    return out


# ------------------------------------------------------------------ property keys


def _schema_keys(blob: bytes, types: dict[int, str]) -> tuple[int, str, dict[str, dict[str, str]]]:
    """(set key, set name, {property key: {name, type}}) from a version 1 SCHEMA blob."""
    key, count, name_len = blob[1], blob[3], blob[4]
    name = blob[5 : 5 + name_len].decode("ascii")
    props: dict[str, dict[str, str]] = {}
    at = 5 + name_len
    for _ in range(count):
        pkey, ptype, plen = blob[at], blob[at + 1], blob[at + 7]
        pname = blob[at + 8 : at + 8 + plen].decode("ascii")
        props[str(pkey)] = {"name": pname, "type": types.get(ptype, "type %d" % ptype)}
        at += 8 + plen + 8
    return key, name, props


def keys_of_declarations(declared: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{set key: {name, props: {property key: {name, type}}}} for the declared sets."""
    return {
        str(decl["key"]): {
            "name": name,
            "props": {k: {"name": p["name"], "type": p["type"]} for k, p in decl["props"].items()},
        }
        for name, decl in declared.items()
    }


def keys_of_bundle(blob: bytes, c: Codecs) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """(header, the keys of every set the bundle declares itself) from an earlier ``.fpk``."""
    header, files = c.tool.read(blob)
    types = {code: name for name, code in c.set_v1.TYPES.items()}
    sets: dict[str, dict[str, Any]] = {}
    for path, body in files.items():
        if not path.startswith("lib/nodescale_features/") or path.endswith("__init__.py"):
            continue
        schema = _module_schema(path, body, c)
        if schema is None:  # a set the core or a pack compiles in: SCHEMA = None
            continue
        key, name, props = _schema_keys(schema, types)
        sets[str(key)] = {"name": name, "props": props}
    return header, sets


def _module_schema(path: str, body: bytes, c: Codecs) -> bytes | None:
    if path.endswith(".mpy"):
        found = [b for b in c.mpy_tables.read_mpy_tables(body).bytes_consts if b[:1] == b"\x01"]
        return found[0] if found else None
    for node in ast.parse(body.decode("utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "SCHEMA" for t in node.targets):
            value = node.value
            return value.value if isinstance(value, ast.Constant) and isinstance(value.value, bytes) else None
    return None


def key_changes(before: dict[str, Any], now: dict[str, Any], source: str) -> list[Problem]:
    """A property key whose name or type is not what *source* recorded for it."""
    out = []
    for skey, was in before.items():
        cur = now.get(skey)
        if cur is None:
            continue
        where = "sets/%s.json" % cur["name"]
        for pkey, old in was.get("props", {}).items():
            new = cur["props"].get(pkey)
            if new is None:
                continue
            if new["name"] != old["name"]:
                out.append(Problem(where, "property %s was %r in %s, and is %r now: a key keeps its name; "
                                          "give %r a new key" % (pkey, old["name"], source, new["name"], new["name"])))
            if new["type"] != old["type"]:
                out.append(Problem(where, "property %s (%s) was %s in %s, and is %s now: a key keeps its type; "
                                          "give the %s reading a new key"
                                          % (pkey, new["name"], old["type"], source, new["type"], new["type"])))
    return out


def read_history(app_dir: str) -> dict[str, Any] | None:
    path = os.path.join(app_dir, HISTORY)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    if not isinstance(doc, dict) or doc.get("format") != HISTORY_FORMAT or not isinstance(doc.get("sets"), dict):
        raise ValueError("%s: not a format %d key history" % (HISTORY, HISTORY_FORMAT))
    return doc


def record_history(app_dir: str, app: str, version: str, now: dict[str, dict[str, Any]]) -> None:
    """Add the keys of the build *version* made to the history; a key already in it stays as it was."""
    doc = read_history(app_dir)
    if doc is None:
        if not now:  # an application with no sets of its own has no keys to keep
            return
        doc = {"format": HISTORY_FORMAT, "app": app, "sets": {}}
    for skey, cur in now.items():
        entry = doc["sets"].setdefault(skey, {"name": cur["name"], "props": {}})
        for pkey, p in cur["props"].items():
            entry["props"].setdefault(pkey, {"name": p["name"], "type": p["type"], "since": version})
    doc["sets"] = {k: doc["sets"][k] for k in sorted(doc["sets"], key=int)}
    for entry in doc["sets"].values():
        entry["props"] = {k: entry["props"][k] for k in sorted(entry["props"], key=int)}
    path = os.path.join(app_dir, HISTORY)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


# ------------------------------------------------------------------ the check


@dataclass
class Report:
    problems: list[Problem]
    bundle_bytes: int | None = None
    files: int | None = None
    declared: dict[str, Any] | None = None
    meta: dict[str, Any] | None = None

    @property
    def ok(self) -> bool:
        return not self.problems


def _load_json(path: str, where: str, problems: list[Problem]) -> Any:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except ValueError as e:
        problems.append(Problem(where, "not JSON: %s" % e))
    return None


def declarations(app_dir: str, c: Codecs, problems: list[Problem]) -> dict[str, Any]:
    """{set name: declaration} for every ``sets/<name>.json`` that passes, the rest as problems."""
    out: dict[str, Any] = {}
    sets_dir = os.path.join(app_dir, "sets")
    if not os.path.isdir(sets_dir):
        return out
    schema = schemas(c)["set"]
    for n in sorted(os.listdir(sets_dir)):
        if n.startswith("."):
            continue
        where = "sets/" + n
        name, ext = os.path.splitext(n)
        if ext != ".json":
            problems.append(Problem(where, "sets/ holds only <name>.json declarations"))
            continue
        doc = _load_json(os.path.join(sets_dir, n), where, problems)
        if doc is None:
            continue
        found = validate(doc, schema)
        if found:
            problems += [Problem(where, f) for f in found]
            continue
        try:
            out[name] = c.set_v1.check(name, doc)
        except c.set_v1.DeclarationError as e:
            problems.append(Problem(where, str(e)))
    return out


def check(app_dir: str, tool: ModuleType, previous: str | None = None) -> Report:  # noqa: C901 -- the steps, in order
    """Check the application in *app_dir*; *previous* is an earlier bundle of it, or None."""
    c = codecs(tool)
    lim = c.limits
    app_dir = os.path.abspath(app_dir)
    name = os.path.basename(app_dir)
    problems: list[Problem] = []
    if not os.path.exists(os.path.join(app_dir, "app.json")):
        return Report([Problem(app_dir, "has no app.json; name an application's directory")])

    # 1. the files against their schemas and the codecs
    meta = _load_json(os.path.join(app_dir, "app.json"), "app.json", problems)
    if meta is not None:
        problems += [Problem("app.json", f) for f in validate(meta, schemas(c)["app"])]
        if isinstance(meta, dict) and meta.get("name") != name:
            problems.append(Problem("app.json", "name is %r, but the folder is %r" % (meta.get("name"), name)))
    if not os.path.exists(os.path.join(app_dir, lim.REQUIRED_FILE)):
        problems.append(Problem(name, "has no %s; the node starts an application from it" % lim.REQUIRED_FILE))
    for reserved in lim.RESERVED_FILES:
        if os.path.exists(os.path.join(app_dir, reserved)):
            problems.append(Problem(reserved, "is the node's own file; rename the application's"))
    declared = declarations(app_dir, c, problems)
    if os.path.exists(os.path.join(app_dir, "spec.json")):
        spec = _load_json(os.path.join(app_dir, "spec.json"), "spec.json", problems)
        if spec is not None:
            problems += [Problem("spec.json", f) for f in validate(spec, schemas(c)["spec"])]

    # 2. the API floor
    if isinstance(meta, dict) and _TYPES["integer"](meta.get("api")) and meta["api"] > API_VERSION:
        problems.append(Problem("app.json", "api %d is newer than any core this SDK knows: the newest is API %d "
                                            "(nodescale-sdk %s), and an older core refuses the bundle"
                                % (meta["api"], API_VERSION, __version__)))

    # 3. key sizes, and a real build
    if len(declared) > lim.MAX_LEARNED_SETS:
        problems.append(Problem("sets/", "%d sets; a node registers at most %d for one application"
                                % (len(declared), lim.MAX_LEARNED_SETS)))
    for set_name, decl in declared.items():
        size = len(c.set_v1.schema_blob(set_name, decl))
        if size > lim.MAX_SCHEMA_BYTES:
            problems.append(Problem("sets/%s.json" % set_name, "its schema is %d B; the limit is %d B"
                                    % (size, lim.MAX_SCHEMA_BYTES)))
    report = Report(problems, declared=declared, meta=meta if isinstance(meta, dict) else None)
    if problems:
        return report
    with tempfile.TemporaryDirectory() as out:
        try:
            _, header, blob = tool.build(name, False, None, out, {}, os.path.dirname(app_dir))
        except SystemExit as e:
            problems.append(Problem(name, str(e.code)))
            return report
    report.bundle_bytes, report.files = len(blob), len(header["files"])
    if len(blob) > lim.MAX_BUNDLE_BYTES:
        problems.append(Problem(name, "its bundle is %d B; a node holds at most %d B"
                                % (len(blob), lim.MAX_BUNDLE_BYTES)))

    # 4. property keys against what shipped before
    now = keys_of_declarations(declared)
    if previous is not None:
        try:
            with open(previous, "rb") as f:
                old_header, before = keys_of_bundle(f.read(), c)
        except (OSError, ValueError) as e:
            problems.append(Problem(previous, "cannot read it as a bundle: %s" % e))
        else:
            label = "%s %s" % (os.path.basename(previous), old_header["version"])
            if old_header["app"] != name:
                problems.append(Problem(previous, "is %r's bundle, not %r's" % (old_header["app"], name)))
            else:
                problems += key_changes(before, now, label)
                if old_header["version"] == meta["version"] and before != now:
                    problems.append(Problem("app.json", "version %s is the previous bundle's, and its sets "
                                                        "changed: a gateway keeps one set of schemas per "
                                                        "version, so give it a new version" % meta["version"]))
    try:
        history = read_history(app_dir)
    except ValueError as e:
        problems.append(Problem(HISTORY, str(e)))
        history = None
    if history is not None:
        problems += key_changes(history["sets"], now, HISTORY)
    return report
