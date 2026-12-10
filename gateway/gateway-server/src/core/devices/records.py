# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Frozen dataclass record types for the in-memory Store.

These are raw records — not entities. Entities (with computed values) are
hydrated from these in use cases. Records are what the Store holds.

Record types:
- NodeConfig: commissioned device identity and config (DB-persistent)
- PropertySyncSnapshot: per-property desired/reported/retry facts (DB-persistent)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class NodeConfig:
    """Commissioned device identity and configuration.

    Key: node_id
    DB-persistent: yes (maps to NodeModel)
    Populated by: hydrate_store at startup, updated by commissioning use cases

    Note on device role classification: this record carries no ``device_type``
    field.  Kind (the pack's device kind, ``envsensor`` say) is a derived value, computed in
    memory from ``Node.device_type`` on the matching ``Node`` in the live
    ``NodeRegistry`` — see
    ``src/core/devices/rules/device_type_helpers.py:derive_device_type``.
    A stored kind would go wrong: inferred from leftover NV-config keys, it
    would keep claiming a device's old role after the device changed role.
    A device that has never
    polled has no role until its first feature-set report arrives.

    What *is* stored is ``feature_mask`` — the raw bitmask the firmware itself
    declares in ``node.featureMask``.  That is a device fact rather than a
    derivation, so it is safe to persist, and it is what lets the gateway
    rebuild device roles at boot instead of showing every device as "Unknown"
    until its first poll.  ``None`` means the mask has never been seen on this
    gateway.
    """

    node_id: str
    device_id: str  # MAC address
    name: str
    is_detached: bool = False
    commissioned_at: float | None = None
    # Who last put this device into service. The DB column has existed since
    # the initial schema but had no writer, so every row read None — an audit
    # question ("who commissioned this?") the gateway could not answer from
    # its own record.
    commissioned_by: str | None = None
    nv_config: dict[str, Any] = field(default_factory=dict)
    # Raw ``node.featureMask`` as last reported by the device. None = never
    # observed; a device seen only by an older gateway build has no mask stored
    # until its next poll.
    feature_mask: int | None = None


@dataclass(frozen=True)
class PropertySyncEntry:
    """The durable facts about one property's convergence.

    ``desired`` is what an operator (or an orchestrator acting for one) asked
    for; ``reported`` is what the device last said. Keeping them apart is the
    whole point of this record — they were one JSON blob before, disambiguated
    only by which handler wrote last, which meant a device reporting a value
    back was indistinguishable from an operator asking for it.

    ``undo_value`` is what the device last reported before the standing target
    was accepted — the seed for the operator's Undo. It is durable for the same
    reason the target is: an operator who reaches for Undo after a gateway
    restart still means "put it back the way it was", and by then nothing live
    remembers what that was.

    ``queued_at`` is when the target was accepted, and it is durable for a
    third reason: it is the only thing that answers "how long has this been
    unconfirmed?". Left in memory, a gateway restart would reset every
    outstanding write's age to zero and, with it, the judgement that a write
    has been pending long enough to be worth a person's attention — so a
    gateway that restarts often would never report one.
    """

    desired: Any = None
    reported: Any = None
    sync_status: str | None = None
    undo_value: Any = None
    queued_at: float | None = None
    source_kind: str | None = None
    source_subsystem: str | None = None
    auto_captured: bool = False

    def has_desired(self) -> bool:
        """Whether an operator target is standing on this property."""
        return self.desired is not None


@dataclass(frozen=True)
class PropertySyncSnapshot:
    """Every tracked property for one node.

    Key: node_id
    DB-persistent: yes (maps to rows of ``property_sync``)

    Keyed per *node* rather than per property on purpose. ``Store.put``
    invokes the persistence callback synchronously and every flush branch
    commits, so the Store's record granularity is the commit granularity — a
    per-property record would mean one COMMIT per property, i.e. thousands at
    startup and a burst on any poll that moved several. The table underneath
    is still per-property, which is what queries and the restart diff need.
    """

    node_id: str
    entries: dict[str, dict[str, PropertySyncEntry]] = field(default_factory=dict)

    def get(self, feature_set: str, prop: str) -> PropertySyncEntry | None:
        """Return one property's entry, or None if it is not tracked."""
        return self.entries.get(feature_set, {}).get(prop)

    def desired_config(self) -> dict[str, dict[str, Any]]:
        """The desired side in the legacy ``nv_config`` nested shape.

        Readers that mean "what did the operator ask for" call this; it is the
        replacement for reaching into the blob.
        """
        out: dict[str, dict[str, Any]] = {}
        for fs_name, props in self.entries.items():
            values = {name: e.desired for name, e in props.items() if e.has_desired()}
            if values:
                out[fs_name] = values
        return out

    def reported_config(self) -> dict[str, dict[str, Any]]:
        """The reported side in the legacy ``nv_config`` nested shape."""
        out: dict[str, dict[str, Any]] = {}
        for fs_name, props in self.entries.items():
            values = {name: e.reported for name, e in props.items() if e.reported is not None}
            if values:
                out[fs_name] = values
        return out
