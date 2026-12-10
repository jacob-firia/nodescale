# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unified Python<->CBOR codec for mesh property values.

This module is the single boundary between gateway-server application code
(which deals in Python native types) and the mesh wire format (CBOR with
firmware-native types). Every outbound value passes through `encode_outbound`;
every inbound value passes through `decode_inbound`.

Responsibilities:
  - String-key <-> integer-key translation (wraps FeatureRegistry)
  - Type coercion per PropType (bool / int / float / arrays)
  - Float32 quantization on encode so desired == reported bit-exactly
  - Symmetric float32 canonicalization: domain coercion (HTTP write) and
    wire ingress (decode) both apply `_canonicalize_float32` so desired
    and reported land on identical clean float64 reprs
  - Inbound display transforms a property's spec hints name (a `mac48`
    kind reads as MAC text). Firmware-version float32 noise (e.g. firmware's
    1.2999999... echo of 1.3) is handled uniformly by the type-based
    `_canonicalize_float32` helper applied to every PropType.FLOAT — the
    older 1-decimal rounding rule was subsumed by that helper and
    removed so 2-decimal versions like 0.71 preserve their precision.

Non-responsibilities:
  - Pydantic schema validation (stays at the HTTP boundary)
  - Semantic unit conversion (lat*1e7, C<->F, etc. - those live in domain rules)
  - CBOR serialization itself (cbor2 handles bytes<->Python)
"""

from __future__ import annotations

import functools
import logging
import math
import struct
from typing import TYPE_CHECKING, Any, NamedTuple, assert_never

from src.core.shared.mac48 import format_mac48
from src.mesh.compiled_specs import compiled_set_hints
from src.mesh.feature_encoder import _NO_INIT, PropType
from src.mesh.features_desc import get_registry
from src.mesh.learned_sets import NodeSchema, node_app_state

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from src.mesh.feature_encoder import FeatureSet
    from src.mesh.learned_sets import LearnedSetsSource

log = logging.getLogger(__name__)


def _is_sparse_delta_shape(value: Any) -> bool:
    return (
        isinstance(value, list | tuple)
        and len(value) == 2
        and isinstance(value[0], int)
        and not isinstance(value[0], bool)
        and isinstance(value[1], list | tuple)
    )


def _build_array_size_table(registry: Any) -> dict[tuple[str, str], int]:
    """Resolve every property's array_max_count to an int, once, up front.

    array_max_count is Union[int, str]; a string names a Constant that may
    be declared on the parent FeatureSet (e.g. 'TAG_MAX_TAGS') **or** in the
    registry's global constants (a cap two feature sets share). Scalar
    properties have array_max_count == 0.

    Resolving at startup rather than on first use is deliberate: an array
    cap the codec cannot see is a schema-level defect, and the first sparse
    delta from a real device is the worst possible place to discover it —
    the poll is discarded, the node keeps answering, and nothing trips the
    offline threshold. ``array_sizes()`` builds this table once; the app's
    startup check of the data model (``src.mesh.data_model``) calls it, so
    raising here fails the server at startup, naming every unresolvable
    property at once. It is not built at import, because the data model is
    complete only once the product has registered its packs' fragments.
    """
    global_consts = {c.name: c.value for c in getattr(registry, "global_constants", []) or []}
    table: dict[tuple[str, str], int] = {}
    unresolved: list[str] = []
    for fs in registry.features.values():
        local_consts = {c.name: c.value for c in getattr(fs, "constants", []) or []}
        for prop in fs.properties:
            raw = getattr(prop, "array_max_count", 0)
            if isinstance(raw, int):
                table[(fs.name, prop.name)] = raw
            elif isinstance(raw, str):
                value = local_consts.get(raw, global_consts.get(raw))
                if value is None:
                    unresolved.append(f"{fs.name}.{prop.name} -> {raw!r}")
                else:
                    table[(fs.name, prop.name)] = int(value)
            else:
                raise TypeError(
                    f"array_max_count must be int or str, got {type(raw).__name__} " f"on {fs.name}.{prop.name}"
                )
    if unresolved:
        raise LookupError(
            "array_max_count names a Constant that is neither on the feature set "
            "nor in the registry's global constants: " + "; ".join(unresolved)
        )
    return table


@functools.cache
def array_sizes() -> dict[tuple[str, str], int]:
    """Every property's canonical array length, resolved once (see `_build_array_size_table`)."""
    return _build_array_size_table(get_registry())


def _resolve_array_size(prop: Any, fs: Any) -> int:
    """Canonical array length for a property (0 for scalars).

    For a compiled set, a plain table read — every entry was resolved and
    validated at startup, see `_build_array_size_table`.
    A set learned from a bundle carries its sizes in its schema blob
    (`learned_sets`), so its property holds a plain int.
    """
    if get_registry().features.get(fs.name) is not fs:
        return int(prop.array_max_count)
    return array_sizes()[(fs.name, prop.name)]


def _resolve_sparse(
    prop: Any,
    fs: Any,
    sparse_value: Sequence[Any],
    prior_value: Any,
    coerce_elem: Callable[[Any], Any],
) -> list[Any]:
    """Resolve a sparse-delta wire form to a canonical-length list.

    sparse_value is the wire-form pair [mask, [values]]. The result list
    has length prop.array_max_count (resolved once, see `array_sizes`),
    copies prior_value where present (truncated to canonical length if
    too long), pads missing slots with prop.init_value (run through
    coerce_elem), then overwrites indices set in the mask.

    Indices >= canonical length are silently dropped — they cannot
    safely be expanded into the result, and raising would lose other
    valid patches in the same delta. Callers that want per-feature
    error reporting should wrap the call themselves.

    Raises ValueError if mask.bit_count() != len(values) — that's
    malformed wire data, not a recoverable schema mismatch.
    """
    mask, values = sparse_value[0], sparse_value[1]

    if mask.bit_count() != len(values):
        raise ValueError(
            f"sparse delta mask has {mask.bit_count()} bits set but values "
            f"has {len(values)} entries (prop={fs.name}.{prop.name})"
        )

    array_count = _resolve_array_size(prop, fs)
    if array_count <= 0:
        raise ValueError(f"sparse delta on non-array prop {fs.name}.{prop.name}")

    if isinstance(prior_value, list):
        base = list(prior_value[:array_count])
        if len(base) < array_count:
            init = _resolve_init_value(prop, coerce_elem)
            base.extend([init] * (array_count - len(base)))
    else:
        if prior_value is not None:
            log.warning(
                "sparse delta prior is wrong type (%s) for prop %s.%s; " "falling back to init_value baseline",
                type(prior_value).__name__,
                fs.name,
                prop.name,
            )
        init = _resolve_init_value(prop, coerce_elem)
        base = [init] * array_count

    vi = 0
    for bit in range(mask.bit_length()):
        if (mask >> bit) & 1:
            # Indices >= array_count are clamped (silently dropped from the
            # baseline) but still consume the corresponding values entry.
            if bit < array_count:
                base[bit] = coerce_elem(values[vi])
            vi += 1

    return base


def _resolve_init_value(prop: Any, coerce_elem: Callable[[Any], Any]) -> Any:
    """Resolve prop.init_value through the per-element coercer.

    NaN init runs through _canonicalize_float32 -> None.
    Integer init runs through int -> int.
    Missing sentinel -> None (no coercion).
    """
    init = getattr(prop, "init_value", _NO_INIT)
    if init is _NO_INIT:
        return None
    return coerce_elem(init)


def _quantize_float32(value: float) -> float:
    """Quantize a Python float64 to the nearest IEEE 754 single-precision value.

    Firmware stores FLOAT properties as IEEE 754 single precision (4 bytes),
    using round-to-nearest-even on receive. Quantizing the same way on the
    gateway before encode guarantees that `desired` (stored in PropertySyncManager)
    will bit-match `reported` (read back from firmware), so they compare with
    strict equality, no tolerance.

    Preserves NaN, +/- Infinity, and the sign of negative zero. Raises
    OverflowError if `value` exceeds the float32 range (~3.4e38) — callers
    are expected to validate range at the HTTP boundary.

    Byte order on the struct calls is irrelevant: pack/unpack is an
    internal round-trip and never reaches the wire (cbor2 handles the
    wire encoding), so "<f" / ">f" / "=f" all produce the same result.
    """
    return struct.unpack("<f", struct.pack("<f", float(value)))[0]


def _canonicalize_float32(value: float | None) -> float | None:
    """Round a float64 widened from a float32 wire value back to the
    shortest decimal that uniquely identifies the float32 value, and
    scrub NaN/Inf to None.

    Float32 carries ~7 significant decimal digits. Widening to Python
    float64 preserves the bit pattern exactly but exposes LSB noise
    past digit 7 - that noise was never signal from firmware, it's
    an artifact of base-2 -> base-10 widening. This function crops the
    noise. Integer-valued and float32-exact values (5.0, 60.0, 0.0)
    pass through unchanged.

    Firmware uses init_value=NaN for unused array slots
    (e.g. a 20-channel reading array with only 19 channels wired).
    NaN and +/- Infinity are not valid JSON (json.dumps rejects with
    allow_nan=False), so this site maps them to None - the unified
    float-handling boundary.

    Preserves None.
    """
    if value is None:
        return None
    if not math.isfinite(value):
        return None
    return float(f"{_quantize_float32(value):.7g}")


def _check_text(value: Any, capacity: int | None) -> str:
    """Validate a TEXT value: a ``str`` whose UTF-8 fits the node's buffer.

    The node keeps a TEXT property in a NUL-terminated char buffer of
    ``array_max_count`` bytes, the NUL included, so the longest value is
    ``capacity - 1`` bytes of UTF-8. The node refuses a write that does not
    fit (whole or nothing), so the gateway refuses it first, where the caller
    can still be told. ``capacity`` None skips the length check (a caller that
    has only the PropType, not the property).
    """
    if not isinstance(value, str):
        raise TypeError(f"TEXT expects str, got {type(value).__name__}")
    if capacity is not None and capacity > 0:
        size = len(value.encode("utf-8"))
        if size > capacity - 1:
            raise ValueError(f"TEXT value is {size} bytes of UTF-8; this property holds at most {capacity - 1}")
    return value


def text_capacity(feature_name: str, prop_name: str, learned: Mapping[str, FeatureSet] | None = None) -> int | None:
    """The buffer size, NUL included, of a TEXT property; None if unknown.

    The longest value the property holds is one byte less. Read from the
    array-size table resolved at startup (see `_build_array_size_table`), or,
    for a set learned from the node's bundle (`learned`, by name), from its
    schema.
    """
    fs = _set_named(feature_name, learned)
    prop = fs.get_prop_by_name(prop_name) if fs is not None else None
    return _size_of(fs, prop) if fs is not None and prop is not None else None


def _set_named(name: str, learned: Mapping[str, FeatureSet] | None) -> FeatureSet | None:
    """The set *name* names: the compiled one, else one learned from the node's bundle."""
    fs = get_registry().features.get(name)
    if fs is None and learned:
        fs = learned.get(name)
    return fs


def _size_of(fs: FeatureSet, prop: Any) -> int | None:
    """A property's array or text size, None for a scalar (see `_resolve_array_size`)."""
    if get_registry().features.get(fs.name) is fs:
        return array_sizes().get((fs.name, prop.name))
    return int(prop.array_max_count) or None


def _coerce_outbound_value(prop_type: PropType, value: Any, capacity: int | None = None) -> Any:
    """Coerce a Python value to the canonical type for its PropType.

    Schema-driven: the caller supplies the PropType from the FeatureRegistry;
    this function decides the Python representation that will serialize to
    the correct CBOR wire type. Exhaustive over PropType — adding a new
    variant to `feature_encoder.PropType` must add a case here.

    ``capacity`` is the property's buffer size (TEXT only, NUL included);
    a TEXT value that does not fit raises ValueError.
    """
    if value is None:
        return None
    match prop_type:
        case PropType.BOOL:
            return bool(value)
        case PropType.UINT8 | PropType.UINT16 | PropType.UINT32 | PropType.INT32 | PropType.UINT64 | PropType.INT64:
            return int(value)
        case PropType.FLOAT:
            return _quantize_float32(value)
        case PropType.FLOAT_ARRAY:
            return [_quantize_float32(v) for v in value]
        case PropType.UINT8_ARRAY | PropType.UINT64_ARRAY:
            return [int(v) for v in value]
        case PropType.BYTE_STRING:
            if isinstance(value, bytes | bytearray):
                return bytes(value)
            if isinstance(value, list):
                return bytes(value)
            raise TypeError(f"BYTE_STRING expects bytes/bytearray/list[int], " f"got {type(value).__name__}")
        case PropType.TEXT:
            # cbor2 encodes a str as a text string (major type 3).
            return _check_text(value, capacity)
        case _ as unreachable:
            assert_never(unreachable)


def _coerce_inbound_value(
    prop: Any,
    fs: Any,
    value: Any,
    prior_value: Any,
) -> Any:
    """Coerce one decoded property value to its canonical Python form.

    For arrays: detect sparse-delta wire shape and resolve against
    prior_value via _resolve_sparse (always returns a canonical-length
    list). Otherwise canonicalize element-wise.

    For scalars: FLOAT is float32-canonicalized; ints, bools, and
    byte arrays pass through unchanged.
    """
    if value is None:
        return None
    match prop.prop_type:
        case PropType.FLOAT:
            return _canonicalize_float32(value)
        case PropType.FLOAT_ARRAY:
            if _is_sparse_delta_shape(value):
                return _resolve_sparse(prop, fs, value, prior_value, _canonicalize_float32)
            return [_canonicalize_float32(v) for v in value]
        case PropType.UINT8_ARRAY | PropType.UINT64_ARRAY:
            if _is_sparse_delta_shape(value):
                return _resolve_sparse(prop, fs, value, prior_value, int)
            return [int(v) for v in value]
        case PropType.BYTE_STRING:
            # cbor2 decodes major-type-2 directly to bytes; pass through as
            # canonical bytes. No sparse-delta path — byte strings are
            # monolithic on the wire (see encode_property in data_model.c).
            if isinstance(value, bytes | bytearray):
                return bytes(value)
            return value  # forward-compat: malformed value bubbles up
        case PropType.TEXT:
            # cbor2 decodes major-type-3 to str. A node writes the buffer up to
            # its NUL; strip a NUL that rode along anyway, so "" means empty.
            if isinstance(value, bytes | bytearray):
                value = bytes(value).decode("utf-8", errors="replace")
            if isinstance(value, str):
                return value.split("\x00", 1)[0]
            raise TypeError(f"TEXT expects a text string, got {type(value).__name__}")
        case _:
            return value  # ints, bools pass through unchanged


def _coerce_outbound_properties(
    data: dict[str, dict[str, Any]],
    learned: Mapping[str, FeatureSet] | None = None,
) -> dict[str, dict[str, Any]]:
    coerced: dict[str, dict[str, Any]] = {}
    for feature_name, props in data.items():
        fs = _set_named(feature_name, learned)
        if fs is None:
            coerced[feature_name] = dict(props)  # unknown; pass through
            continue
        coerced[feature_name] = {}
        for prop_name, value in props.items():
            prop = fs.get_prop_by_name(prop_name)
            if prop is None:
                coerced[feature_name][prop_name] = value
                continue
            coerced[feature_name][prop_name] = _coerce_outbound_value(prop.prop_type, value, _size_of(fs, prop))
    return coerced


def coerce_outbound_properties(
    data: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Apply PropType-based coercion (type canonicalization + float32 quantization)
    to a property dict, preserving string keys.

    Used on the write path: the canonical write function calls this before
    storing values in PropertySyncManager, so desired matches reported
    bit-exactly after the firmware round-trip.

    NOTE: this intentionally does NOT apply the inbound display transforms
    (a `mac48` property read as text). Those live in decode_inbound and only
    apply when reading values off the mesh.
    """
    return _coerce_outbound_properties(data)


def _coerce_domain_value(prop_type: PropType, value: Any, capacity: int | None = None) -> Any:
    """Coerce to canonical Python type, canonicalizing float32 reprs.

    Used at the HTTP boundary. Floats are canonicalized via
    `_canonicalize_float32` (`:.7g` shortest-decimal round-trip) so that a
    user-supplied `2.1`, a wire echo `2.0999999046325684`, and a re-read of
    a previously stored noisy `nv_config` value all land on the same clean
    float64 in the domain layer. Wire egress still re-quantizes via
    `_coerce_outbound_value`.
    """
    if value is None:
        return None
    match prop_type:
        case PropType.BOOL:
            return bool(value)
        case PropType.UINT8 | PropType.UINT16 | PropType.UINT32 | PropType.INT32 | PropType.UINT64 | PropType.INT64:
            return int(value)
        case PropType.FLOAT:
            return _canonicalize_float32(value)
        case PropType.FLOAT_ARRAY:
            return [_canonicalize_float32(v) for v in value]
        case PropType.UINT8_ARRAY | PropType.UINT64_ARRAY:
            return [int(v) for v in value]
        case PropType.BYTE_STRING:
            if isinstance(value, bytes | bytearray):
                return bytes(value)
            if isinstance(value, list):
                return bytes(value)
            raise TypeError(f"BYTE_STRING expects bytes/bytearray/list[int], " f"got {type(value).__name__}")
        case PropType.TEXT:
            return _check_text(value, capacity)
        case _ as unreachable:
            assert_never(unreachable)


def coerce_domain_properties(
    data: dict[str, dict[str, Any]],
    learned: Mapping[str, FeatureSet] | None = None,
) -> dict[str, dict[str, Any]]:
    """Apply PropType-based canonicalization WITHOUT float32 quantization.

    Used at the HTTP boundary: the user's input becomes the canonical
    domain representation (int <-> float coercion) but
    retains its full float64 precision. Float32 quantization happens
    only at the wire-egress boundary inside encode_outbound. A set the
    registry does not compile is read from `learned` (the node's learned
    sets, by name).
    """
    coerced: dict[str, dict[str, Any]] = {}
    for feature_name, props in data.items():
        fs = _set_named(feature_name, learned)
        if fs is None:
            coerced[feature_name] = dict(props)  # unknown; pass through
            continue
        coerced[feature_name] = {}
        for prop_name, value in props.items():
            prop = fs.get_prop_by_name(prop_name)
            if prop is None:
                coerced[feature_name][prop_name] = value
                continue
            coerced[feature_name][prop_name] = _coerce_domain_value(prop.prop_type, value, _size_of(fs, prop))
    return coerced


def encode_outbound(
    data: dict[str, dict[str, Any]],
    prior_state: dict[str, dict[str, Any]] | None = None,
    *,
    schema: NodeSchema | None = None,
) -> dict[int, dict[int, Any]]:
    """Translate a domain-layer property dict into CBOR-ready wire form.

    Takes `{feature_name: {prop_name: value}}` (string-keyed) and returns
    `{feature_key: {prop_key: value}}` (integer-keyed), ready for cbor2.dumps.
    Applies per-PropType coercion so values round-trip correctly through CBOR.

    With the node's state (`prior_state`), a set whose key does not name it in
    the node's pack (`node_pack`) is left out: a key may mean another set in
    another pack, and the twin of a set the node has left would otherwise ride
    every poll under that key into the new pack's set (TheoryOfOps.md
    5.3). It stays pending, and goes out if the node runs that set again. The
    pack is the one the twin holds, so the one poll that carries a node's new
    pack was encoded for its old one.

    `schema` is the node's (`learned_sets.NodeSchema`, built from the same
    twin), so a key that names a set learned from the node's bundle holds back
    a compiled set at that key too, and a set learned from the bundle is
    written by the bundle's schema. A set neither compiled nor learned is left
    out.
    """
    learned_out: dict[int, dict[int, Any]] = {}
    if prior_state is not None or schema is not None:
        node = schema if schema is not None else NodeSchema(node_pack({}, prior_state), registry=get_registry())
        compiled = get_registry().features
        learned = {fs.name: fs for fs in node.learned.values()}
        for name, props in _coerce_outbound_properties(
            {n: p for n, p in data.items() if n not in compiled and n in learned}, learned
        ).items():
            fs = learned[name]
            learned_out[fs.key] = {_learned_key(fs, prop): value for prop, value in props.items()}
        data = {
            name: props
            for name, props in data.items()
            if name in compiled and node.set_for_key(compiled[name].key) is compiled[name]
        }
    return {**get_registry().encode_message(_coerce_outbound_properties(data)), **learned_out}


def _learned_key(fs: FeatureSet, prop_name: str) -> int:
    prop = fs.get_prop_by_name(prop_name)
    if prop is None:
        raise KeyError(f"Unknown property {prop_name!r} in learned feature set {fs.name!r}")
    return int(prop.key)


def _as_mac48(value: Any) -> Any:
    """A ``mac48`` property's value as text: each uint64, or each element of an array, as
    ``aa:bb:cc:dd:ee:ff``. None, whole or as an element, stays None."""
    if isinstance(value, list):
        return [_as_mac48(v) for v in value]
    return format_mac48(value) if isinstance(value, int) else value


def _prop_hints(feature_name: str, schema: NodeSchema | None) -> Mapping[str, Any]:
    """The spec hints of each property of the set *feature_name*, by property key as text."""
    hints = schema.learned_hints(feature_name) if schema is not None else None
    if hints is None:
        hints = compiled_set_hints().get(feature_name, {})
    return hints.get("props", {})




def _lookup_prior(
    prior_state: dict[str, dict[str, Any]] | None,
    feature_name: str,
    prop_name: str,
) -> Any:
    """Look up the prior value of one property from a per-node feature_data snapshot.

    Returns None if prior_state is None, or if the feature set / prop is not
    in the snapshot. The returned value may itself be None (NaN scrub
    result), an empty list, or a stale full list — all of those are valid
    inputs to _resolve_sparse.
    """
    if prior_state is None:
        return None
    fs_data = prior_state.get(feature_name)
    if not isinstance(fs_data, dict):
        return None
    return fs_data.get(prop_name)


def _coerce_inbound_properties(
    data: dict[str, dict[str, Any]],
    prior_state: dict[str, dict[str, Any]] | None = None,
    *,
    tolerant: bool = False,
    schema: NodeSchema | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """Apply per-property inbound coercion to a decoded property dict.

    For each (feature, prop, value) triple the function looks up the
    prior value of that property in `prior_state` (if any) and passes
    it to `_coerce_inbound_value`. That call resolves any
    sparse-delta wire shape into a canonical-length list using the
    prior baseline; non-sparse values are canonicalized element-wise.
    A property whose spec hints give it the `mac48` kind then reads as
    MAC text (`_as_mac48`).

    Returns (coerced, failures). With `tolerant=False` any exception
    raised while coercing a value propagates and `failures` is always
    empty. With `tolerant=True` the failing property is dropped, every
    other property still lands, and `failures["<feature>.<prop>"]`
    carries `"<ExceptionType>: <message>"` so the caller can name what
    was lost. One undecodable value must cost one field, never the
    whole response — the response also carries the properties that
    tell us the device is alive.

    `schema` is the node's (`learned_sets.NodeSchema`), so a set learned from
    its bundle coerces by its own properties; without one, by the compiled sets.
    """
    registry = get_registry()
    coerced: dict[str, dict[str, Any]] = {}
    failures: dict[str, str] = {}
    for feature_name, props in data.items():
        fs = schema.set_by_name(feature_name) if schema is not None else registry.features.get(feature_name)
        coerced[feature_name] = {}
        hints = _prop_hints(feature_name, schema)
        for prop_name, value in props.items():
            prop = fs.get_prop_by_name(prop_name) if fs else None
            try:
                if prop is not None:
                    prior_value = _lookup_prior(prior_state, feature_name, prop_name)
                    value = _coerce_inbound_value(prop, fs, value, prior_value)
                    if hints.get(str(prop.key), {}).get("kind") == "mac48":
                        value = _as_mac48(value)
                coerced[feature_name][prop_name] = value
            except Exception as exc:
                if not tolerant:
                    raise
                failures[f"{feature_name}.{prop_name}"] = f"{exc.__class__.__name__}: {exc}"
    return coerced, failures


def node_pack(
    data: dict[int, dict[int, Any]],
    prior_state: dict[str, dict[str, Any]] | None = None,
) -> str | None:
    """The pack a node's application belongs to: ``app.pack`` from this
    report, else from the node's prior state; ``None`` for a node that names
    none (older firmware, or a bundle built before packs).

    A node's set keys are unique within the core and its pack, so its pack
    decides what a key names. ``app`` is a core set, readable on every node,
    so the report that carries a new pack is read in that pack's namespace.
    """
    registry = get_registry()
    app = registry.features.get("app")
    if app is None:
        return None
    prop = app.get_prop_by_name("pack")
    if prop is None:
        return None
    wire = data.get(app.key)
    if isinstance(wire, dict) and isinstance(wire.get(prop.key), str):
        return wire[prop.key] or None
    prior = (prior_state or {}).get("app") or {}
    pack = prior.get("pack")
    return pack if isinstance(pack, str) and pack else None


def node_schema(
    data: dict[int, dict[int, Any]],
    prior_state: dict[str, dict[str, Any]] | None = None,
    learned: LearnedSetsSource | None = None,
    built_sets: dict[bytes, FeatureSet] | None = None,
) -> NodeSchema:
    """The sets a node runs, for one report (`data`; ``{}`` to encode for the twin).

    Its pack is `node_pack`'s. With `learned`, the sets learned from the bundle
    the node's ``app`` set names (this report's, else the twin's) follow the
    compiled ones. `built_sets` is the caller's cache of learned sets built.
    """
    sets = learned.sets_for(node_app_state(data, prior_state, get_registry())) if learned is not None else None
    return NodeSchema(node_pack(data, prior_state), sets, built_sets, registry=get_registry())


def decode_inbound(
    data: dict[int, dict[int, Any]],
    prior_state: dict[str, dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Translate a CBOR-decoded wire-form dict into domain-layer shape.

    Takes `{feature_key: {prop_key: value}}` (integer-keyed from cbor2.loads)
    and returns `{feature_name: {prop_name: value}}` (string-keyed). Applies
    per-property normalization (e.g. tag-MAC formatting). Float32 wire-noise
    on FLOAT/FLOAT_ARRAY props is handled uniformly by `_canonicalize_float32`
    in `_coerce_inbound_value`.

    prior_state: per-node prior feature_data dict (typically
    `NodeRegistry.get_feature_data_snapshot(mac)`). When a sparse-delta
    arrives, indices not set in the bitmask are filled from the prior.
    None means "no prior" — sparse deltas patch a fresh init_value-padded
    baseline.
    """
    decoded = get_registry().decode_message(data, node_pack(data, prior_state))
    coerced, _ = _coerce_inbound_properties(decoded, prior_state=prior_state)
    return coerced


class PartialDecode(NamedTuple):
    """Result of `decode_inbound_partial`: what landed, and what was skipped, by cause.

    The two skip channels have different remediations, so they are kept
    apart: `unknown_keys` is version skew between firmware and this
    schema; `coercion_failures` is a known property whose value this codec
    could not turn into its canonical form.
    """

    decoded: dict[str, dict[str, Any]]
    """{feature_name: {property_name: value}} — every property that landed."""

    unknown_keys: dict[str, str]
    """{str(feature_key): message} — keys this schema does not know, skipped."""

    coercion_failures: dict[str, str]
    """{"feature.prop": "ExcType: message"} — known keys whose value would not coerce, dropped."""


def decode_inbound_partial(
    data: dict[int, dict[int, Any]],
    prior_state: dict[str, dict[str, Any]] | None = None,
    *,
    schema: NodeSchema | None = None,
) -> PartialDecode:
    """Translate a CBOR-decoded wire-form dict into domain-layer shape,
    skipping what cannot be decoded instead of failing on it.

    Property integer keys are unique, stable, and never reused once deployed
    (see features_desc.py), so a known key always means the same property
    regardless of the sender's firmware version. Decoding is therefore a
    per-key comparison: known keys are translated and pass through normal
    coercion (float32 canonicalization, tag-MAC
    formatting); unknown keys — newer firmware adding a property, or older
    firmware emitting a since-retired one — are skipped and reported in
    `unknown_keys`. This mirrors the firmware's own tolerant reader
    (data_model.c logs and skips unknown keys from the gateway).

    A known key whose *value* the codec cannot coerce (a malformed sparse
    delta, a type this schema does not expect) is dropped on its own and
    reported in `coercion_failures`; every sibling property still lands.
    The alternative — letting the exception escape — throws away the whole
    response, including the properties that prove the device is alive, and
    a device that keeps answering never trips the offline threshold: it
    reads as online and frozen. A coercion failure is deterministic on the
    same bytes, so a re-send would fail identically; the caller is expected
    to acknowledge the report and record the loss, exactly as for unknown
    keys.

    A feature-set key is read in the namespace of the node's pack
    (`node_pack`) beside the core's: two packs may use one key (TheoryOfOps.md 5.3).

    A feature set whose keys are ALL unknown still appears in the result as
    an empty dict — its presence on the wire proves the device runs it, and
    downstream classification keys off feature-set presence. An unknown
    feature-set key is skipped wholesale (its property names are
    unknowable) and reported.

    prior_state: per-node prior feature_data dict (typically
    `NodeRegistry.get_feature_data_snapshot(mac)`). When a sparse-delta
    arrives, indices not set in the bitmask are filled from the prior.
    None means "no prior" — sparse deltas patch a fresh init_value-padded
    baseline.

    `schema` is the node's (`learned_sets.NodeSchema`): the compiled sets
    first, then the sets learned from the bundle the node runs. Without one the
    node is read with the compiled sets alone, in the pack `node_pack` names.

    See `decode_inbound` for the strict (raise-on-mismatch) variant used by
    test fixtures and any caller that prefers fail-fast behavior.
    """
    node = schema if schema is not None else node_schema(data, prior_state)
    pack = node.pack
    decoded: dict[str, dict[str, Any]] = {}
    unknown: dict[str, str] = {}
    for fk, fv in data.items():
        fs = node.set_for_key(fk)
        if fs is None:
            where = f" in pack {pack!r}" if pack else ""
            unknown[str(fk)] = f"Unknown feature set key: {fk}{where}"
            continue
        known: dict[str, Any] = {}
        unknown_keys: list[int] = []
        for pk, value in fv.items():
            prop = fs.get_prop_by_key(pk)
            if prop is None:
                unknown_keys.append(pk)
            else:
                known[prop.name] = value
        decoded[fs.name] = known
        if unknown_keys:
            keys_str = ", ".join(str(k) for k in sorted(unknown_keys))
            unknown[str(fk)] = (
                f"Unknown property key(s) {keys_str} in feature set "
                f"'{fs.name}' (skipped; {len(known)} known decoded)"
            )
    coerced, failures = _coerce_inbound_properties(decoded, prior_state=prior_state, tolerant=True, schema=node)
    return PartialDecode(coerced, unknown, failures)
