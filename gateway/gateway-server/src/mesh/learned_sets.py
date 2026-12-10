# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A node's feature sets: the compiled data model's first, then those learned from its bundle.

A node may run an application whose feature sets this gateway was not built
with. The gateway learns them from the bundle when it is uploaded (the core's
``firmware/learned`` store) and, for a node running that bundle, reads them here:

* ``NodeSchema.set_for_key(key)`` tries the compiled registry first (the core's
  sets, then the node's pack's, ``FeatureRegistry.set_for_key``), and only then
  the node's learned sets. A compiled set always wins, so a node with no
  application, or one running an application this repository builds, resolves
  exactly as before.
* ``NodeSchema.set_by_name(name)`` finds the same sets by name. A learned set is
  never named like a compiled one (the learner refuses it), so a name means one
  set; a learned set a compiled one shadows at its key is not reachable by name
  either.

A learned set is rebuilt as an ordinary ``FeatureSet`` from its v1 schema blob,
so every codec path (coercion, sparse arrays, encoding) handles it unchanged. Its
array sizes and initial values come from the blob, not the compiled table.
"""

from __future__ import annotations

import struct
from typing import TYPE_CHECKING, Any, Protocol

from src.mesh.feature_encoder import ChangeDetect, FeatureSet, PropAccess, PropDescriptor, PropType
from src.mesh.features_desc import get_registry

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

__all__ = [
    "LearnedSetsSource",
    "NodeSchema",
    "SchemaProp",
    "SchemaSet",
    "as_feature_set",
    "node_app_state",
]


class SchemaProp(Protocol):
    """One property as a v1 schema blob describes it (``core.firmware.rules.bundle_schemas.LearnedProp``)."""

    @property
    def key(self) -> int: ...
    @property
    def name(self) -> str: ...
    @property
    def type(self) -> int: ...
    @property
    def access(self) -> int: ...
    @property
    def change_detect(self) -> int: ...
    @property
    def array_count(self) -> int: ...
    @property
    def init(self) -> bytes: ...


class SchemaSet(Protocol):
    """One learned feature set (``core.firmware.rules.bundle_schemas.LearnedSet``)."""

    @property
    def key(self) -> int: ...
    @property
    def name(self) -> str: ...
    @property
    def props(self) -> Iterable[SchemaProp]: ...
    @property
    def blob(self) -> bytes: ...
    @property
    def hints(self) -> Mapping[str, Any]:
        """The set's spec hints (``{"label": ..., "props": {"<key>": {...}}}``)."""
        ...


class LearnedSetsSource(Protocol):
    def sets_for(self, app_state: Mapping[str, Any]) -> Mapping[int, SchemaSet]:
        """The learned sets of the bundle a node runs, by key, from its ``app`` set; empty if none."""
        ...


_FLOAT_INIT = (PropType.FLOAT, PropType.FLOAT_ARRAY)


def _init_value(prop: SchemaProp) -> int | float:
    if PropType(prop.type) in _FLOAT_INIT:
        return float(struct.unpack_from("<f", prop.init)[0])
    return int(struct.unpack_from("<q", prop.init)[0])


def as_feature_set(learned: SchemaSet, built_sets: dict[bytes, FeatureSet] | None = None) -> FeatureSet:
    """The learned set as a ``FeatureSet``, its sizes and initial values from its blob.

    *built_sets* keeps the sets already built, by blob (a blob's set never
    changes), for a caller that resolves the same node on every poll.
    """
    built = built_sets.get(learned.blob) if built_sets is not None else None
    if built is None:
        props = [
            PropDescriptor(
                name=p.name,
                key=p.key,
                prop_type=PropType(p.type),
                access=PropAccess(p.access),
                change_detect=ChangeDetect(p.change_detect),
                array_max_count=p.array_count,
                init_value=_init_value(p),
            )
            for p in learned.props
        ]
        built = FeatureSet(
            name=learned.name, key=learned.key, properties=props, include_in_features_mask=False, opt_in=True
        )
        if built_sets is not None:
            built_sets[learned.blob] = built
    return built


def node_app_state(
    data: Mapping[int, Mapping[int, Any]], prior_state: Mapping[str, Any] | None, registry: Any = None
) -> dict[str, Any]:
    """The node's ``app`` set: the twin's, updated by this report's (``app`` is a core set)."""
    state = dict((prior_state or {}).get("app") or {})
    app = (registry or get_registry()).features.get("app")
    wire = data.get(app.key) if app is not None else None
    if app is not None and isinstance(wire, dict):
        for pk, value in wire.items():
            prop = app.get_prop_by_key(pk)
            if prop is not None:
                state[prop.name] = value
    return state


class NodeSchema:
    """The feature sets one node runs, compiled first (see the module docstring)."""

    __slots__ = ("_by_name", "_hints", "_learned", "_pack", "_registry")

    def __init__(
        self,
        pack: str | None,
        learned: Mapping[int, SchemaSet] | None = None,
        built_sets: dict[bytes, FeatureSet] | None = None,
        registry: Any = None,
    ) -> None:
        self._registry = registry if registry is not None else get_registry()
        self._pack = pack
        self._learned: dict[int, FeatureSet] = {}
        self._by_name: dict[str, FeatureSet] = {}
        self._hints: dict[str, Mapping[str, Any]] = {}
        for key, s in (learned or {}).items():
            if self._registry.set_for_key(key, pack) is not None:
                continue  # a compiled set at this key wins
            fs = as_feature_set(s, built_sets)
            self._learned[key] = fs
            self._by_name[fs.name] = fs
            self._hints[fs.name] = s.hints

    @property
    def pack(self) -> str | None:
        return self._pack

    @property
    def learned(self) -> Mapping[int, FeatureSet]:
        """The node's learned sets no compiled set shadows, by key."""
        return self._learned

    def set_for_key(self, key: int) -> FeatureSet | None:
        fs = self._registry.set_for_key(key, self._pack)
        return fs if fs is not None else self._learned.get(key)

    def learned_hints(self, name: str) -> Mapping[str, Any] | None:
        """The spec hints of the learned set *name*; None for a set the node did not learn."""
        return self._hints.get(name)

    def set_by_name(self, name: str) -> FeatureSet | None:
        fs = self._registry.features.get(name)
        return fs if fs is not None else self._by_name.get(name)
