# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Registered-schema quarantine filter for NV property sync.

An image without a pack can carry persisted RW_NV residue for feature sets its
composed registry never registered — e.g. a pack's properties left in a
``NodeConfig.nv_config`` by a previous image that had the pack, then booted
under the demo product. Such properties can never encode via
``codec.encode_outbound``: its name→key translation raises on an unregistered
feature set. Replaying them would be a permanent no-op that either errors on
every poll or sits as eternal PENDING.

This module partitions an ``nv_config``-shaped mapping into the properties whose
feature set IS in the composed registry (``syncable``) and those whose feature
set is not (``quarantined``). The quarantine is graceful and non-destructive:
quarantined properties are excluded from the push but never removed from stored
config; the caller surfaces them once as a MEDIUM ErrorStore record.

For a fully-registered product — any product whose registry
contains every feature set present in the config — the partition is a no-op:
every set is registered, so ``quarantined`` is empty and ``syncable`` is
value-equal to the input. That is the filter's whole risk contract: it
must not change a push when every set is registered.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.mesh.features_desc import get_registry

if TYPE_CHECKING:
    from collections.abc import Collection


def registered_feature_set_names() -> frozenset[str]:
    """Feature-set names in the composed registry — the set that can encode.

    Sourced from the same registry ``codec.encode_outbound`` translates against
    (``get_registry().features``), so "registered here" is exactly "encodable on
    the wire". On a composition without a pack that pack's sets are absent; on a product with
    every pack every set is present, which is what makes the derived filter a no-op.
    """
    return frozenset(get_registry().features)


def partition_registered_nv(
    nv_config: dict[str, dict[str, Any]] | None,
    registered: Collection[str],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Split an nv_config-shaped mapping by registered-vs-unregistered feature set.

    Returns ``(syncable, quarantined)``. Both preserve the
    ``{feature_set: {prop: value}}`` shape; each feature set lands wholly in one
    side (a feature set is registered or it is not — encodability is per-set).

    Non-destructive: the input is not mutated and every retained sub-dict is a
    shallow copy, so a caller may hand ``syncable`` straight into the write path
    without aliasing stored config. Non-dict feature-set values (never expected in
    a well-formed config) are skipped, matching the ``isinstance(props, dict)``
    guard the push handler applied before this filter existed.
    """
    registered_set = frozenset(registered)
    syncable: dict[str, dict[str, Any]] = {}
    quarantined: dict[str, dict[str, Any]] = {}
    for fs_name, props in (nv_config or {}).items():
        if not isinstance(props, dict):
            continue
        target = syncable if fs_name in registered_set else quarantined
        target[fs_name] = dict(props)
    return syncable, quarantined
