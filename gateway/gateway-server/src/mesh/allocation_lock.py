# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The feature-key allocation lock: the core's, and one per pack.

The core's lock (``shared/feature_allocation.lock.yaml`` in the framework) holds
the core's feature sets, the enable-mask positions of the framework's packs'
sets and the bits reserved for product packs. Each pack's lock
(``packs/<pack>/feature_allocation.lock.yaml``) holds the keys and names of its
own sets, the reserved bits they hold, their property tombstones and their
property inventory, so a pack's keys are recorded with the pack.
:func:`load_merged` reads them all back as the one table the checks compare the
data model with.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

if TYPE_CHECKING:
    from collections.abc import Iterable

LOCK_NAME = "feature_allocation.lock.yaml"
#: The core's lock, relative to the framework's root.
CORE_LOCK = Path("shared") / LOCK_NAME

_MERGED_SECTIONS = ("properties", "retired_properties", "property_inventory")


def pack_lock_paths(roots: Iterable[Path]) -> list[Path]:
    """Every pack's lock under each root's ``packs/`` folder, each once, in path order."""
    found = {path.resolve() for root in roots for path in Path(root).glob(f"packs/*/{LOCK_NAME}")}
    return sorted(found)


def _read(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        msg = f"{path} must parse to a mapping"
        raise TypeError(msg)
    return data


def read_lock(path: Path) -> dict[str, Any]:
    """One lock file, parsed."""
    return _read(Path(path))


def load_merged(framework_root: Path, roots: Iterable[Path] = ()) -> dict[str, Any]:
    """The core's lock with every pack lock under ``framework_root`` and ``roots`` merged in.

    A pack set takes its ``position`` from its lock's ``pack_set_positions``,
    or the core's.

    Raises:
        ValueError: two locks claim the same range, record the same set, or
            give one enable-mask bit to two sets; a pack lock claims a bit
            the core does not reserve for packs.
    """
    merged = copy.deepcopy(_read(Path(framework_root) / CORE_LOCK))
    positions = dict(merged.get("pack_set_positions") or {})
    reserved = set(merged.get("reserved_pack_positions") or [])
    merged.setdefault("ranges", {})
    merged.setdefault("feature_sets", [])
    for section in _MERGED_SECTIONS:
        merged[section] = dict(merged.get(section) or {})
    for path in pack_lock_paths([framework_root, *roots]):
        pack = _read(path)
        for name, bit in (pack.get("pack_set_positions") or {}).items():
            if bit not in reserved or bit in positions.values() or name in positions:
                msg = f"{path}: enable-mask bit {bit} for {name!r} is not reserved for packs, or is already held"
                raise ValueError(msg)
            positions[name] = bit
        merged["pack_set_positions"] = positions
        for name, bounds in (pack.get("ranges") or {}).items():
            if name in merged["ranges"]:
                msg = f"{path}: the range of {name!r} is already recorded"
                raise ValueError(msg)
            merged["ranges"][name] = bounds
        for entry in pack.get("feature_sets") or []:
            entry = dict(entry)
            if entry.get("name") in positions:
                entry["position"] = positions[entry["name"]]
            merged["feature_sets"].append(entry)
        for section in _MERGED_SECTIONS:
            for set_name, value in (pack.get(section) or {}).items():
                if set_name in merged[section]:
                    msg = f"{path}: {section} of {set_name!r} is already recorded"
                    raise ValueError(msg)
                merged[section][set_name] = value
    return merged
