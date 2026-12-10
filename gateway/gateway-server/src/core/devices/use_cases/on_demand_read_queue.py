# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Per-node queue of one-shot, deadband-bypassing property reads.

Most node properties are reported differentially: firmware suppresses values
that haven't changed past their deadband to save LoWPAN bandwidth. A handful
of properties (an accelerometer's raw axes, say) are deadband-suppressed
under normal operation but need full-precision values on demand during
calibration.

This queue is the gateway-side half of that mechanism. A caller (e.g. a
calibration endpoint) enqueues `{feature_name: [prop_name, ...]}` keyed by
node MAC; the next ``MeshGateway.poll_node`` for that node drains the entry
and appends it as the second positional element of the ``get`` RPC's args
array. Firmware ORs those targets into its differential-changes mask so the
response includes them on that one cycle, regardless of deadband, and folds
them into its snapshot so the *next* plain ``get`` doesn't re-report them.

String→integer key translation happens at enqueue time so callers can use
human names (`"pwr"`, `"vBat"`); the drained payload is wire-ready
``{feature_key: [prop_key, ...]}``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from src.core.shared.clock import monotonic
from src.mesh.features_desc import get_registry

if TYPE_CHECKING:
    from collections.abc import Mapping

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DrainedTargets:
    """One drained force-read batch: wire-ready keys, human names, and the
    monotonic time of the EARLIEST enqueue in the batch (for latency)."""

    wire: dict[int, list[int]]
    names: dict[str, list[str]]
    enqueued_monotonic: float


class OnDemandReadQueue:
    """In-memory per-MAC queue of force-report targets.

    Multiple enqueues for the same node coalesce — the union of requested
    props is delivered on the next poll. ``drain`` is destructive: it pops
    the entry, since the firmware folds force-reported props back into its
    snapshot and they should not be re-requested implicitly.

    Not persisted. Targets queued for a node that never polls again
    (offline forever, deregistered) accumulate; the payload is small and
    can be garbage-collected by the caller via ``discard(mac)`` if needed.
    """

    def __init__(self) -> None:
        self._queue: dict[str, dict[int, set[int]]] = {}
        self._enqueued_at: dict[str, float] = {}

    def enqueue(self, mac: str, targets: Mapping[str, list[str]]) -> None:
        """Queue one-shot reads for ``mac``.

        Unknown feature names or property names are skipped with a warning
        rather than raised — a stale calibration UI shouldn't crash the
        queue. Idempotent: re-enqueueing the same prop is a no-op.
        """
        registry = get_registry()
        node_targets = self._queue.setdefault(mac, {})
        self._enqueued_at.setdefault(mac, monotonic())
        for fname, pnames in targets.items():
            try:
                fkey = registry.get_feature_key(fname)
            except KeyError:
                log.warning("on_demand_read_queue: unknown feature %r, skipping", fname)
                continue
            bucket = node_targets.setdefault(fkey, set())
            for pname in pnames:
                try:
                    pkey = registry.get_key(fname, pname)
                except KeyError:
                    log.warning(
                        "on_demand_read_queue: unknown property %s.%s, skipping",
                        fname,
                        pname,
                    )
                    continue
                bucket.add(pkey)

    def drain(self, mac: str) -> DrainedTargets | None:
        """Pop and return the queued batch for ``mac``, or ``None`` if empty.

        ``wire`` keeps the previous return shape (``{feature_key: [prop_key,
        ...]}`` with property keys sorted ascending so the encoded CBOR is
        deterministic). ``names`` is the registry-reversed human view used
        for FORCE_READ_RETURNED events; ``enqueued_monotonic`` is the earliest
        enqueue time of the batch (earliest-wins for honest worst-case
        latency).
        """
        entry = self._queue.pop(mac, None)
        enqueued = self._enqueued_at.pop(mac, None)
        if not entry:
            return None
        registry = get_registry()
        names: dict[str, list[str]] = {}
        for fkey, pkeys in entry.items():
            fname = registry.get_feature_name(fkey)
            names[fname] = sorted(registry.get_name(fname, pkey) for pkey in pkeys)
        return DrainedTargets(
            wire={fkey: sorted(pkeys) for fkey, pkeys in entry.items()},
            names=names,
            enqueued_monotonic=enqueued if enqueued is not None else monotonic(),
        )

    def has_pending(self, mac: str) -> bool:
        return mac in self._queue

    def snapshot(self) -> dict[str, dict[str, list[str]]]:
        """Read-only view of pending force-read targets, keyed by MAC →
        {feature_name: [prop_name, ...]}. Empty dict when nothing pending.

        Reverses the int-key translation ``enqueue`` applied, using the same
        feature registry. Property names are sorted for deterministic output.
        Does NOT mutate the queue (unlike ``drain``) — safe to call from a
        diagnostic read.
        """
        registry = get_registry()
        result: dict[str, dict[str, list[str]]] = {}
        for mac, node_targets in self._queue.items():
            named: dict[str, list[str]] = {}
            for fkey, pkeys in node_targets.items():
                fname = registry.get_feature_name(fkey)
                named[fname] = sorted(registry.get_name(fname, pkey) for pkey in pkeys)
            result[mac] = named
        return result

    def discard(self, mac: str) -> None:
        """Drop any queued targets for ``mac`` without consuming them.

        Useful when a node is deregistered or known-permanently-offline so
        the queue doesn't accumulate stale entries.
        """
        self._queue.pop(mac, None)
        self._enqueued_at.pop(mac, None)
