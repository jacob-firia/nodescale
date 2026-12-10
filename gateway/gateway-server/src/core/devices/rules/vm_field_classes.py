# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""How each field of a device view model changes: the one list the change gate reads.

Every device view model (each variant of the device union, with the
sub-models a pack's variant carries) is cached, and the cache
decides whether a rebuild *changed* the device by comparing a change key: the
serialized VM less the fields that move without the device changing. Fleet
answers memoize on that decision, so a field in the wrong class is either a
memo that misses on every poll (a clock-driven field left in the key) or one
that serves a stale answer (a real change left out of it).

Each field path is in exactly one class:

``STABLE``
    Changes only when the device's state changes. In the change key.
``VOLATILE_AT_SOURCE``
    Real data the device reports that moves on most polls: RSSI, battery,
    positions, sensor readings. In the change key, because it is real; whether to
    coarsen it is a product decision, not this module's.
``REQUEST_TIME``
    Moves because time passes or because of poll timing, not because the
    device changed: when it was last heard, when it is next due, a countdown
    whether the firmware or the gateway clock runs it. Out of the change key.
    The cache stores every rebuild, so the served value is the one as of the
    device's last rebuild; it never needs its own trigger.

Paths use the serialized (camelCase) names, dotted, with ``[]`` for the items
of a list: ``expectedDownState.elapsedSeconds``, ``driftAlarms[].propKey``. An
entry may name a sub-model, which classifies everything below it. This module
classifies the fields every variant shares (:data:`BASE_FIELD_CLASSES`) and the
discriminator; a pack classifies the sub-model its variant adds, in
``PackRegistration.vm_field_classes`` under the sub-model's serialized name,
and :data:`VM_FIELD_CLASSES` composes the two. A unit test walks the schemas of
the variants a product composes and fails on any field the composed registry
does not classify and on any entry that names no field, so a new field cannot
be added without a decision about how it changes.

The free-form ``metadata`` dict on a state-chain link has no schema to walk.
Its countdown keys are dropped by the state-chain projection in
``src.core.shared.state_chain_key``, which a pack's caches may share; that list
and the ``REQUEST_TIME`` entries under any ``stateChain`` are held equal by a
unit test.

Pure module: no imports beyond the standard library.
"""

from __future__ import annotations

import re
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping


class ChangeClass(StrEnum):
    STABLE = "stable"
    VOLATILE_AT_SOURCE = "volatile_at_source"
    REQUEST_TIME = "request_time"


S = ChangeClass.STABLE
V = ChangeClass.VOLATILE_AT_SOURCE
R = ChangeClass.REQUEST_TIME


# Fields every variant carries at its top level. A pack whose sub-model repeats
# them classifies them under its own name from this table.
BASE_FIELD_CLASSES: Mapping[str, ChangeClass] = MappingProxyType(
    {
        "id": S,
        "name": S,
        "macAddress": S,
        "isOnline": S,
        "lastSeen": R,
        # The server-computed freshness tier. Built against the clock, but it flips
        # at most twice per silence and the freshness sweep rebuilds a VM when it
        # does, so a flip is a change.
        "quality": S,
        # Moves only when a poll is missed: exactly the transition the freshness
        # widget exists to show.
        "failedPolls": S,
        "maxFailedPolls": S,
        "nextPollAt": R,
        # The measured poll cycle, not a configured setting: it jitters from poll
        # to poll, and in the key it made most polls of a still device a change.
        "pollIntervalSec": R,
        # The radio whose mesh the node is on: moves only when the node moves.
        "mesh": S,
        "primaryStateLabel": S,
        "primaryStateTone": S,
        "primaryStateReason": S,
        "primaryStateReasonShort": S,
        "nodeStatus": S,
        "signalStrength": V,
        "meshRssi": V,
        "rssiPercent": V,
        "batterySoc": V,
        "batteryLevel": V,
        "chargePhase": S,
        "isCharging": S,
        "lowBattLockout": S,
        "lat": S,
        "lng": S,
        "activeAlarmCount": S,
        "hasUnacknowledged": S,
        "isCommissioned": S,
        "isAdministrativelyEnabled": S,
        "isIdentifying": S,
        "isDetached": S,
        "hasAppSet": S,
        "expectedDownState.label": S,
        "expectedDownState.cause": S,
        "expectedDownState.deadlineIso": S,
        # Counts up with the clock while a device reboots; the chip's label, cause
        # and deadline say which episode it is.
        "expectedDownState.elapsedSeconds": R,
        "expectedDownState.expectedTotalSeconds": S,
        "firmware.mainCur": S,
        "firmware.mainSet": S,
        "firmware.mainPct": V,
        "firmware.coprocCur": S,
        "firmware.coprocSet": S,
        "firmware.coprocPct": V,
        "driftAlarms[].propKey": S,
        "driftAlarms[].desiredValue": S,
        "driftAlarms[].lastReportedValue": S,
        "driftAlarms[].pendingSinceIso": S,
        # Computed when the model is dumped, from the gateway clock.
        "secondsSinceLastHeard": R,
    }
)


CORE_FIELD_CLASSES: Mapping[str, ChangeClass] = MappingProxyType({**BASE_FIELD_CLASSES, "kind": S})
"""The fields the core classifies: the shared ones and the variant discriminator."""


def under(prefix: str, fields: Mapping[str, ChangeClass]) -> dict[str, ChangeClass]:
    """*fields* as paths below the sub-model *prefix*."""
    return {f"{prefix}.{path}": cls for path, cls in fields.items()}


# ── The change-key strip ─────────────────────────────────────────────────────

StripTree = dict[str, "StripTree | None"]
"""Nested path segments to remove; ``None`` marks a key removed whole."""


def snake(segment: str) -> str:
    """*segment* in the snake_case spelling a by-name dump uses."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", segment).lower()


def _add(tree: StripTree, segments: list[str]) -> None:
    head, *rest = segments
    if not rest:
        tree[head] = None
        return
    child = tree.get(head)
    if child is None:
        if head in tree:
            return  # already removed whole
        child = tree[head] = {}
    _add(child, rest)


def _segments(path: str) -> list[str]:
    out: list[str] = []
    for part in path.split("."):
        if part.endswith("[]"):
            out.extend([part[:-2], "[]"])
        else:
            out.append(part)
    return out


def _strip_tree(paths: Iterable[str]) -> StripTree:
    """*paths* as a tree, each segment also in its snake_case spelling.

    The cache serializes a view model by field name, not by alias, so the
    snake_case spelling is the one it meets; the camelCase one serves a dump by
    alias.
    """
    tree: StripTree = {}
    for path in paths:
        segments = _segments(path)
        _add(tree, segments)
        _add(tree, [snake(s) for s in segments])
    return tree


class VmFieldClasses:
    """The composed registry: the core's classes and each pack's sub-model.

    ``install`` takes ``(sub-model, classes)`` pairs from the packs; the
    sub-model is the serialized name of the field the pack's variant adds and
    the classes are paths relative to it. Composition refuses a sub-model two
    packs classify and one that names a field the core classifies, and keeps
    what it had installed.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """Back to the core's classes alone."""
        self._compose({})

    def install(self, contributions: Iterable[tuple[str, Mapping[str, ChangeClass]]]) -> None:
        """Compose the core's classes with *contributions*, replacing any installed before."""
        by_prefix: dict[str, Mapping[str, ChangeClass]] = {}
        twice: set[str] = set()
        for prefix, classes in contributions:
            if prefix in by_prefix:
                twice.add(prefix)
            by_prefix[prefix] = classes
        refusals = [f"sub-model {p!r} is classified twice" for p in sorted(twice)]
        refusals += [
            f"sub-model {p!r} is a field the core classifies" for p in sorted(by_prefix) if p in CORE_FIELD_CLASSES
        ]
        if refusals:
            raise ValueError("view-model field classes refused: " + "; ".join(refusals))
        self._compose(by_prefix)

    def _compose(self, by_prefix: Mapping[str, Mapping[str, ChangeClass]]) -> None:
        composed = dict(CORE_FIELD_CLASSES)
        for prefix, classes in by_prefix.items():
            composed.update(under(prefix, classes))
        self._classes: Mapping[str, ChangeClass] = MappingProxyType(composed)
        self._sub_models = tuple(by_prefix)
        # One tree for every level: a sub-model's paths are relative to it and
        # the base fields' to the variant, and the cache applies the tree at
        # the top level and inside each sub-model, so a path classified in
        # either place leaves the key wherever a level carries it.
        levels = [CORE_FIELD_CLASSES, *by_prefix.values()]
        self._tree = _strip_tree(
            path for classes in levels for path, c in classes.items() if c is ChangeClass.REQUEST_TIME
        )

    @property
    def field_classes(self) -> Mapping[str, ChangeClass]:
        """Every composed view-model field path and how it changes."""
        return self._classes

    @property
    def sub_models(self) -> tuple[str, ...]:
        """The sub-models the packs classify, by serialized (camelCase) name."""
        return self._sub_models

    @property
    def strip_tree(self) -> StripTree:
        """The ``REQUEST_TIME`` paths, relative to their level, as a tree.

        What leaves the change key at the variant's top level and inside each
        sub-model in :attr:`sub_models`.
        """
        return self._tree

    def paths_of(self, cls: ChangeClass) -> frozenset[str]:
        """The composed paths in *cls*."""
        return frozenset(path for path, c in self._classes.items() if c is cls)


VM_FIELD_CLASSES = VmFieldClasses()
"""The installed registry; the composition root installs the product's packs."""


def strip(value: Any, tree: StripTree) -> Any:
    """*value* less every path in *tree*, as a copy; *value* itself is not mutated.

    A path that is absent, or that meets a value of the wrong shape (a None
    sub-model, a scalar where a dict was expected), is skipped, so a partial or
    malformed dump degrades to "nothing stripped" rather than raising.
    """
    if isinstance(value, list):
        items = tree.get("[]")
        return [strip(item, items) for item in value] if items else value
    if not isinstance(value, dict):
        return value
    out = {}
    for key, item in value.items():
        if key in tree:
            sub = tree[key]
            if sub is None:
                continue
            out[key] = strip(item, sub)
        else:
            out[key] = item
    return out


def changed_paths(old: Any, new: Any, prefix: str = "") -> list[str]:
    """The registry-style paths of the leaves that differ between two dumps.

    Paths are spelled as in ``VM_FIELD_CLASSES``: dotted, with ``[]`` for the
    items of a list. Two lists of one length are compared item by item and
    report under ``name[]``; lists of different lengths, and any value whose
    shape changed, report the path itself. Each path is reported once.
    """
    if old == new:
        return []
    if isinstance(old, dict) and isinstance(new, dict):
        out: list[str] = []
        for key in dict.fromkeys([*old, *new]):
            path = f"{prefix}.{key}" if prefix else str(key)
            for sub in changed_paths(old.get(key), new.get(key), path):
                if sub not in out:
                    out.append(sub)
        return out
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        out = []
        for a, b in zip(old, new, strict=True):
            for sub in changed_paths(a, b, f"{prefix}[]"):
                if sub not in out:
                    out.append(sub)
        return out
    return [prefix]
