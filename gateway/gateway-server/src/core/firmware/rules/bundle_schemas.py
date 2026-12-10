# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The feature sets an application bundle declares, read and checked at upload.

An application registers its own feature sets on the node with
``nodescale.dm.register(SCHEMA)``, where ``SCHEMA`` is a bytes constant in the
generated module ``lib/nodescale_features/<set>.{mpy,py}`` the bundle carries. The
gateway learns a set by reading that constant, never by running the module: a
``.mpy``'s from its constant table, a source module's from its syntax tree.

``parse_schema_v1`` makes the node's own checks (``firmware/core/dm_schema.c``,
``dm_schema_open``), so a blob the gateway accepts is one the node registers.
``learn_bundle`` then decides, set by set, against the gateway's compiled data
model:

* a set identical to the compiled set of its key (in the bundle's pack) is
  already known, and nothing is learned;
* a set at a compiled set's key with a different blob is refused: the compiled
  set wins, so a node's data never decodes two ways;
* a set named like a compiled set at another key is refused: the twin and the
  API key sets by name;
* any other set must sit in an application's key range, and is learned.

An optional ``spec.cbor`` in the bundle carries display hints (labels, units,
alarms) keyed by set name and property key; they are checked against the
blob they describe. A bundle is learned whole or refused whole.

Pure: no I/O.
"""

from __future__ import annotations

import ast
import hashlib
import struct
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from src.core.firmware.rules.bundle_rules import BundleHeader, parse_bundle
from src.mesh import bundle_limits, spec_v1
from src.mesh.feature_encoder import ChangeDetect, PropAccess, PropType
from src.mesh.mpy_tables import read_mpy_tables

__all__ = [
    "APP_KEY_RANGE",
    "CompiledSets",
    "LearnError",
    "LearnedBundle",
    "LearnedProp",
    "LearnedSet",
    "bundle_files",
    "learn_bundle",
    "parse_schema_v1",
    "schema_from_module",
]

#: The node's file system (AppGuide 6); a bundle cannot be larger and still install.
MAX_BUNDLE_BYTES = bundle_limits.MAX_BUNDLE_BYTES
#: The sets a node registers for one application (AppGuide 3.6).
MAX_LEARNED_SETS = bundle_limits.MAX_LEARNED_SETS
#: 64 properties of 15-character names come to about 2 KB.
MAX_SCHEMA_BYTES = bundle_limits.MAX_SCHEMA_BYTES
MAX_SPEC_BYTES = spec_v1.MAX_BYTES
#: An application set's key: never the core's 1 to 31, and NV-capable.
APP_KEY_RANGE = (32, 0xEF)

SCHEMA_VERSION = 1
FEATURES_DIR = "lib/nodescale_features/"
SPEC_FILE = "spec.cbor"

# The blob's type, access and change-detect numbers, as plain ints: the arrays, and the unsigned
# counts an array may name.
_PROP_TYPE_MAX = int(max(PropType))
_ARRAYS = frozenset(
    int(t)
    for t in (PropType.FLOAT_ARRAY, PropType.UINT8_ARRAY, PropType.UINT64_ARRAY, PropType.BYTE_STRING, PropType.TEXT)
)
_COUNTS = frozenset(int(t) for t in (PropType.UINT8, PropType.UINT16, PropType.UINT32))
_ACCESS_MASK = int(PropAccess.READ | PropAccess.WRITE | PropAccess.NV | PropAccess.VOLATILE)
_ACCESS_WRITE = int(PropAccess.WRITE)
_CHANGE_DETECT_MAX = int(max(ChangeDetect))
_NO_INDEX = 0xFF
_PROP_FIXED = 8  # key, type, access, change detect, array count (2), count index, name length
_INIT_LEN = 8


class LearnError(ValueError):
    """The bundle's feature sets cannot be learned; the message says why."""


@dataclass(frozen=True, slots=True)
class LearnedProp:
    key: int
    name: str
    type: int
    access: int
    change_detect: int
    array_count: int
    count_index: int
    init: bytes

    @property
    def writable(self) -> bool:
        return bool(self.access & _ACCESS_WRITE)


@dataclass(frozen=True, slots=True)
class LearnedSet:
    """A feature set as its v1 schema blob describes it."""

    key: int
    name: str
    position: int
    props: tuple[LearnedProp, ...]
    blob: bytes
    hints: dict[str, Any] = field(default_factory=dict, compare=False)

    @property
    def sha(self) -> str:
        """SHA-256 of the blob: the set's identity on the wire."""
        return hashlib.sha256(self.blob).hexdigest()

    def prop_by_key(self, key: int) -> LearnedProp | None:
        return next((p for p in self.props if p.key == key), None)


@dataclass(frozen=True, slots=True)
class LearnedBundle:
    """What a bundle teaches the gateway."""

    header: BundleHeader
    sets: tuple[LearnedSet, ...]
    spec: bytes | None
    notes: tuple[str, ...]


class CompiledSets(Protocol):
    """The compiled data model, as the learner reads it (``FeatureRegistry``)."""

    @property
    def features(self) -> Any: ...

    def set_for_key(self, key: int, pack: str | None = None) -> Any: ...

    def schema_blob(self, fs: Any) -> bytes: ...

    def pack_of(self, name: str) -> str: ...


def parse_schema_v1(blob: bytes) -> LearnedSet:  # noqa: C901 -- the node's checks, one by one
    """A v1 schema blob, checked as ``dm_schema_open`` checks it, plus unique property names."""
    if len(blob) > MAX_SCHEMA_BYTES:
        raise LearnError(f"a schema of {len(blob)} B exceeds {MAX_SCHEMA_BYTES} B")
    if len(blob) < 5 or blob[0] != SCHEMA_VERSION:
        raise LearnError("not a version 1 schema")
    key, position, count, name_len = blob[1], blob[2], blob[3], blob[4]
    if name_len == 0 or len(blob) < 5 + name_len:
        raise LearnError("the set's name is cut short")
    if not 1 <= count <= 64:
        raise LearnError("a set has 1 to 64 properties")
    if position >= 32 and position != _NO_INDEX:
        raise LearnError("the enable bit is outside the mask")
    name = _ascii(blob[5 : 5 + name_len], "set")
    pos = 5 + name_len
    props: list[LearnedProp] = []
    while pos < len(blob):
        if len(props) >= count or len(blob) - pos < _PROP_FIXED:
            raise LearnError("the property list does not match its count")
        pkey, ptype, access, change = blob[pos : pos + 4]
        (array_count,) = struct.unpack_from("<H", blob, pos + 4)
        count_index, plen = blob[pos + 6], blob[pos + 7]
        need = _PROP_FIXED + plen + _INIT_LEN
        if len(blob) - pos < need:
            raise LearnError("the property list does not match its count")
        if plen == 0:
            raise LearnError("a property has no name")
        pname = _ascii(blob[pos + _PROP_FIXED : pos + _PROP_FIXED + plen], "property")
        if ptype > _PROP_TYPE_MAX:
            raise LearnError(f"{pname}: unknown type {ptype}")
        if access & ~_ACCESS_MASK:
            raise LearnError(f"{pname}: unknown access flags")
        if change > _CHANGE_DETECT_MAX:
            raise LearnError(f"{pname}: unknown change detection")
        if ptype in _ARRAYS and array_count == 0:
            raise LearnError(f"{pname}: an array with no length")
        if ptype not in _ARRAYS and (array_count != 0 or count_index != _NO_INDEX):
            raise LearnError(f"{pname}: a scalar with an array length")
        if any(p.key == pkey for p in props):
            raise LearnError(f"two properties share key {pkey}")
        init = bytes(blob[pos + _PROP_FIXED + plen : pos + need])
        props.append(LearnedProp(pkey, pname, ptype, access, change, array_count, count_index, init))
        pos += need
    if len(props) != count:
        raise LearnError("the property list does not match its count")
    for p in props:
        if p.count_index != _NO_INDEX:
            if p.count_index >= count:
                raise LearnError(f"{p.name}: names a count property that is not there")
            if props[p.count_index].type not in _COUNTS:
                raise LearnError(f"{p.name}: its count property is not an unsigned integer")
    if len({p.name for p in props}) != len(props):
        raise LearnError("two properties share a name")
    return LearnedSet(key, name, position, tuple(props), bytes(blob))


def _ascii(raw: bytes, what: str) -> str:
    try:
        return raw.decode("ascii")
    except UnicodeDecodeError:
        raise LearnError(f"a {what} name is not ASCII") from None


def schema_from_module(path: str, body: bytes) -> bytes | None:
    """The ``SCHEMA`` bytes of a generated set module, or None if it has none.

    A set the core compiles in has ``SCHEMA = None``: the node already holds it.
    """
    if path.endswith(".mpy"):
        try:
            consts = read_mpy_tables(body).bytes_consts
        except ValueError as exc:
            raise LearnError(f"{path}: {exc}") from exc
        schemas = [c for c in consts if c[:1] == bytes([SCHEMA_VERSION])]
        if len(schemas) > 1:
            raise LearnError(f"{path}: more than one schema constant")
        return schemas[0] if schemas else None
    try:
        tree = ast.parse(body.decode("utf-8"))
    except (SyntaxError, UnicodeDecodeError) as exc:
        raise LearnError(f"{path}: {exc}") from exc
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "SCHEMA" for t in node.targets):
            value = node.value
            return value.value if isinstance(value, ast.Constant) and isinstance(value.value, bytes) else None
    return None


def bundle_files(blob: bytes, header: BundleHeader) -> dict[str, bytes]:
    """The bundle's files by path; *header* is ``parse_bundle``'s, which checked the sizes."""
    at = 8 + int.from_bytes(blob[4:8], "little")
    files: dict[str, bytes] = {}
    for path, size in header.files:
        files[path] = blob[at : at + size]
        at += size
    return files


def learn_bundle(blob: bytes, compiled: CompiledSets) -> LearnedBundle:
    """Read and check every feature set *blob* declares; LearnError refuses the bundle."""
    if len(blob) > MAX_BUNDLE_BYTES:
        raise LearnError(f"a bundle of {len(blob)} B exceeds the node's {MAX_BUNDLE_BYTES} B")
    header = parse_bundle(blob)
    files = bundle_files(blob, header)
    pack = header.pack or None

    learned: list[LearnedSet] = []
    notes: list[str] = []
    # Every set the bundle carries, learned or compiled, by name: property key -> writable.
    carried: dict[str, dict[int, bool]] = {}
    for path, body in sorted(files.items()):
        result = _learn_module(path, body, compiled, pack)
        if result is None:
            continue
        name, props, learned_set, note = result
        carried[name] = props
        if learned_set is not None:
            learned.append(learned_set)
        if note is not None:
            notes.append(note)
    if len(learned) > MAX_LEARNED_SETS:
        raise LearnError(f"{len(learned)} sets; a node registers {MAX_LEARNED_SETS}")
    keys = [s.key for s in learned]
    if len(set(keys)) != len(keys):
        raise LearnError("two sets share a key")

    spec_raw = files.get(SPEC_FILE)
    if spec_raw is None:
        return LearnedBundle(header, tuple(learned), None, tuple(notes))
    try:
        spec = spec_v1.check(spec_v1.decode(spec_raw), carried)
    except spec_v1.SpecError as exc:
        raise LearnError(str(exc)) from exc
    hints = spec.get("sets", {})
    learned = [replace(s, hints=dict(hints.get(s.name, {}))) for s in learned]
    return LearnedBundle(header, tuple(learned), spec_raw, tuple(notes))


def _learn_module(
    path: str, body: bytes, compiled: CompiledSets, pack: str | None
) -> tuple[str, dict[int, bool], LearnedSet | None, str | None] | None:
    """One file's set: its name, its properties (key -> writable), the set if it is learned, and a
    note on why nothing is learned; None for a file that is not a set module."""
    if not path.startswith(FEATURES_DIR):
        return None
    module = path[len(FEATURES_DIR) :].rsplit(".", 1)[0]
    if module == "__init__" or "/" in module:
        return None
    raw = schema_from_module(path, body)
    if raw is None:
        fs = compiled.features.get(module)
        props = {p.key: bool(p.access & _ACCESS_WRITE) for p in fs.properties} if fs is not None else {}
        return module, props, None, f"{module}: no schema (a set the core compiles in)"
    s = parse_schema_v1(raw)
    if s.name != module:
        raise LearnError(f"{path} carries the set {s.name!r}")
    props = {p.key: p.writable for p in s.props}
    existing = compiled.set_for_key(s.key, pack)
    if existing is not None:
        if existing.name == s.name and compiled.schema_blob(existing) == s.blob:
            return s.name, props, None, f"{s.name}: the compiled {compiled.pack_of(s.name)} set; nothing learned"
        raise LearnError(f"{s.name}: differs from the compiled set at key {s.key}, which wins")
    if s.name in compiled.features:
        raise LearnError(f"{s.name}: the name of the compiled {compiled.pack_of(s.name)} set")
    if not APP_KEY_RANGE[0] <= s.key <= APP_KEY_RANGE[1]:
        raise LearnError(f"{s.name}: key {s.key} is outside an application's {APP_KEY_RANGE[0]} to {APP_KEY_RANGE[1]}")
    return s.name, props, s, None
