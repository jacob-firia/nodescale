# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""How a node declares its enabled feature sets, decoded.

A node names the sets it runs in ``node.featSets``: an array of feature-set
keys, pinned and layout-independent. The gateway reads that declaration and
nothing else; with none, the sets present in the node's polls classify it:

  1. ``featSets`` names a known set -> keys mapped through the registry
  2. else                           -> the poll's key-presence set

The dialects are told apart by property *presence*, never by firmware
version. A ``featSets`` array that names no known set (zero padding only, or
only keys this gateway does not define) declares nothing. ``node.featureMask``
is never decoded into set names.

Presence-based classification (step 2) is the correctness backbone; the
declaration is a hint that lets a device be classified a beat early.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.mesh.features_desc import get_registry

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping


def _names_from_featsets(
    node_props: dict[str, Any] | None,
    pack: str | None = None,
    learned: Mapping[int, str] | None = None,
) -> set[str]:
    """Decode ``node.featSets`` (an array of feature-set keys) to names.

    Pinned and layout-independent: each key resolves through the registry in
    the namespace of the node's pack (``app.pack``) beside the core's, since
    two packs may use one key (TheoryOfOps.md 5.3). Unknown keys (a newer firmware
    enabling a set this gateway does not yet define, or a pack it does not
    carry) are dropped — the declaration is append-only forever, so an old
    gateway safely under-describes a new device.

    ``learned`` names, by key, the sets learned from the bundle the node runs.
    A key the compiled registry resolves is read as the compiled set, as the
    codec reads it, so the prune keeps exactly the sets the decoder fills.
    """
    if not node_props:
        return set()
    feat_sets = node_props.get("featSets")
    if not isinstance(feat_sets, list | tuple):
        return set()
    registry = get_registry()
    names: set[str] = set()
    for key in feat_sets:
        entry = registry.set_for_key(key, pack)
        if entry is not None:
            names.add(entry.name)
        elif learned and key in learned:
            names.add(learned[key])
    return names


def declared_enabled_sets(
    node_props: dict[str, Any] | None,
    pack: str | None = None,
    learned: Mapping[int, str] | None = None,
) -> set[str] | None:
    """The enabled feature-set names the device *declares*, or ``None``.

    Only a declaration may drive destructive decisions such as pruning a
    device's data and config; key presence is what the gateway happened to
    see, not what the device says it runs. ``None`` means no trustworthy
    declaration: no ``featSets``, or a ``featSets`` that names no known set.
    ``pack`` is the node's ``app.pack``, the namespace its ``featSets`` keys
    are in; ``learned`` the sets learned from the bundle it runs, by key.
    """
    return _names_from_featsets(node_props, pack, learned) or None


def decode_enabled_sets(
    node_props: dict[str, Any] | None,
    polled_set_names: Iterable[str],
    pack: str | None = None,
) -> set[str]:
    """Resolve a device's enabled feature-set NAMES via the declaration precedence.

    Args:
        node_props: the accumulated ``node`` feature data for the device
            (may carry ``featSets``), or ``None`` if ``node`` has not been
            polled yet.
        polled_set_names: the feature-set names present on the wire this device
            has reported (the key-presence backbone of the classification).
        pack: the device's ``app.pack``, the namespace of its ``featSets``
            keys beside the core's; ``None`` for a device that names none.

    Returns:
        The set of enabled feature-set names: the ``featSets`` declaration,
        else key presence. A declaration that is absent, or names only
        unknown keys, falls through to key presence, so a device is at worst
        under-described, never mis-classified.
    """
    declared = declared_enabled_sets(node_props, pack)
    if declared is not None:
        return declared
    return set(polled_set_names)
