# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Diag-socket sub-views over the in-memory ViewModelCache.

Backs the ``vm-cache`` diag command (routed by
``src.core.observability.use_cases.diag_handlers.handle_vm_cache``). The
views live here in the devices context -- not in diag_handlers -- because
they read the devices-owned ``ViewModelCache`` internals and call its
injected pure node-VM builder. This matches the alarms diag
pattern: the composition root constructs a :class:`VmCacheDiagViews` and
puts it on ``app.state``, so diag_handlers receives it as a runtime
object like every other handler dependency.

The cache holds ONE per-device VM half: ``_node_vms``
keyed by node_id (a pack's flat view model rides the union
variant it embeds). ``_cached_nodes`` / ``_inputs`` / the node registry stay
MAC-keyed, so the device sub-view resolves between the two key spaces.

**Hard rule:** these views NEVER call ``recompute_for_node`` or any
cache-mutating path -- that writes the cache every reader is served from.
The rebuild diff calls the cache's injected **pure** ``_node_vm_builder``
with a freshly built context, compares the result against the cached VM,
and discards it.

Every method returns a plain JSON-safe dict: the diag socket serializes
with ``json.dumps(default=str)``, which silently mangles enums / sets /
dataclasses, so each view converts by hand or via ``model_dump(mode="json")``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast

# The cache's own time-volatile field set -- reused so the rebuild diff
# ignores exactly the fields the cache itself ignores when deciding whether
# a VM changed. Importing it (rather than re-listing) keeps the two in lockstep.
from src.core.devices.aggregate.view_model_cache import time_volatile_fields
from src.core.shared.state_chain_key import semantic_state_chain

_ANOMALY_CAP = 25


class VmCacheDiagViews:
    """Read-only diag views over a live ViewModelCache + node registry + context service."""

    def __init__(self, view_model_cache: Any, node_registry: Any, context_service: Any = None) -> None:
        self._cache = view_model_cache
        self._node_registry = node_registry
        self._context_service = context_service

    # ------------------------------------------------------------------
    # Key resolution -- _node_vms is keyed by node_id; nodes/inputs by MAC
    # ------------------------------------------------------------------

    def _wid_for(self, mac: str) -> str:
        """The cache's effective node-VM key for a MAC: its cached
        ``VMBuildInputs.node_id``, falling back to the MAC itself."""
        inputs = self._cache._inputs.get(mac)
        wid = getattr(inputs, "node_id", None)
        return wid if wid is not None else mac

    def _resolve_device(self, identifier: str) -> tuple[str, str]:
        """Resolve a diag identifier to ``(node_vm_key, mac)``.

        The operator may pass either key, so accept both:

        * an identifier already present in ``_node_vms`` is a node-VM
          key -- reverse-resolve the MAC from the cached inputs;
        * otherwise treat it as a MAC and resolve its node-VM key via
          ``_wid_for`` (the cache's own effective-key rule).
        """
        if identifier in self._cache._node_vms:
            wid = identifier
            mac = next(
                (m for m, inp in self._cache._inputs.items() if getattr(inp, "node_id", None) == wid),
                identifier,
            )
            return wid, mac
        return self._wid_for(identifier), identifier

    # ------------------------------------------------------------------
    # summary -- fleet-level cache shape + anomalies
    # ------------------------------------------------------------------

    def summary(self) -> dict[str, Any]:
        """Cache population counts + key-mismatch anomalies (capped).

        Answers "is the cache even populated / coherent?". Counts the three
        internal maps. Two anomaly directions (resolved across the
        node_id ↔ MAC key split):

        * ``node_without_device_vm`` -- a cached node with no device VM.
          ``recompute_for_node`` caches every polled node unconditionally but
          only builds a device VM when the device VM builder is wired, so this
          is reported only then (otherwise every node would be a permanent
          false positive). The genuine signal: a node whose VM build failed.
        * ``device_vm_without_cached_node`` -- a device VM whose backing MAC is
          absent from ``_cached_nodes``. No restriction needed.

        ``version`` is the cache's change token, and ``field_changes`` counts,
        per field path, the version moves that field took part in. Compared
        with the poll count, they say whether answers memoized on the version
        are being kept, and which field is costing them if not.
        """
        node_vms = self._cache._node_vms
        cached_nodes = self._cache._cached_nodes

        builds_vms = getattr(self._cache, "_node_vm_builder", None) is not None
        node_without_vm = [mac for mac in cached_nodes if self._wid_for(mac) not in node_vms] if builds_vms else []

        # node-VM key -> backing MAC (reverse of _wid_for over cached inputs);
        # a VM key with no inputs entry maps to itself so it still anomaly-checks.
        wid_to_mac = {self._wid_for(mac): mac for mac in self._cache._inputs}
        vm_without_node = [wid for wid in node_vms if wid_to_mac.get(wid, wid) not in cached_nodes]

        truncated = len(node_without_vm) > _ANOMALY_CAP or len(vm_without_node) > _ANOMALY_CAP

        return {
            "version": self._cache.version,
            "field_changes": dict(sorted(self._cache.field_changes.items(), key=lambda kv: (-kv[1], kv[0]))),
            "counts": {
                "node_vms": len(node_vms),
                "cached_nodes": len(cached_nodes),
                "inputs": len(self._cache._inputs),
            },
            "anomalies": {
                "node_without_device_vm": sorted(node_without_vm)[:_ANOMALY_CAP],
                "device_vm_without_cached_node": sorted(vm_without_node)[:_ANOMALY_CAP],
                "truncated": truncated,
            },
        }

    # ------------------------------------------------------------------
    # device -- one device's cached VM, its inputs, node meta, rebuild diff
    # ------------------------------------------------------------------

    def device(self, identifier: str) -> dict[str, Any]:
        """Why does the UI show X for this device? Four sections in one dict.

        ``identifier`` may be the node_id (the cache key) or the MAC.

        1. ``cached_vm`` -- exactly what the dashboard has (the cache's own
           ``model_dump(mode="json")``; the union device VM with any flat
           view model it embeds; ``lastSeen`` / ``secondsSinceLastHeard`` are the
           staleness fields).
        2. ``build_inputs`` -- the cached ``VMBuildInputs`` made JSON-safe by hand.
        3. ``node`` -- metadata only from the cached node aggregate (never the
           Node itself).
        4. ``rebuild_diff`` -- a side-effect-free re-build via the injected pure
           node builder, diffed against the cached VM with time-volatile
           fields stripped. ``changed`` (stable fields) is the stale-cache
           signal; empty ``changed`` means the twin itself holds the value the
           UI shows.
        """
        wid, mac = self._resolve_device(identifier)
        cached = self._cache.get_node_vm(wid)
        if cached is None:
            return {"error": f"no cached VM for {identifier}", "known_count": len(self._cache._node_vms)}

        out: dict[str, Any] = {}
        out["cached_vm"] = _dump_vm(cached)
        out["build_inputs"] = self._build_inputs_section(mac)
        out["node"] = self._node_section(mac)
        out["rebuild_diff"] = self._rebuild_diff_section(mac, wid, cached)
        return out

    def _build_inputs_section(self, mac: str) -> dict[str, Any]:
        inputs = self._cache._inputs.get(mac)
        if inputs is None:
            return {"error": "no cached inputs"}
        ws = inputs.node_status
        return {
            "name": inputs.name,
            "node_id": inputs.node_id,
            "active_alarm_count": inputs.active_alarm_count,
            # NodeStatusEnum -> its name (json.dumps mangles enums under default=str).
            "node_status": ws.name if hasattr(ws, "name") else str(ws),
            # PropertySyncState objects -> per-status counts, never the objects.
            "sync_states": _count_sync_states(inputs.sync_states),
            # The actual feature-set names the cache used (set -> sorted list).
            # Same registry->cached-node fallback as _node_section, so the two
            # sections can't disagree when a node left the registry but its VM
            # is still cached.
            "feature_set_names": sorted(
                _get_feature_names(self._node_registry.get(mac) or self._cache._cached_nodes.get(mac))
            ),
        }

    def _node_section(self, mac: str) -> dict[str, Any]:
        node = self._node_registry.get(mac)
        if node is None:
            node = self._cache._cached_nodes.get(mac)
        if node is None:
            return {"error": "no cached node"}
        last_seen = getattr(getattr(node, "connectivity", None), "last_seen", None)
        return {
            "device_id": getattr(node, "device_id", None),
            "feature_set_names": sorted(_get_feature_names(node)),
            # connectivity.last_seen is a float unix ts (NOT a datetime).
            "last_seen": (
                datetime.fromtimestamp(float(last_seen), tz=UTC).isoformat() if last_seen is not None else None
            ),
        }

    def _rebuild_diff_section(self, mac: str, wid: str, cached_vm: Any) -> dict[str, Any]:
        if self._context_service is None:
            return {"error": "ctx_unavailable: context service not injected"}
        builder = self._cache._node_vm_builder
        if builder is None:
            return {"error": "ctx_unavailable: cache has no node_vm_builder"}
        node = self._node_registry.get(mac) or self._cache._cached_nodes.get(mac)
        if node is None:
            return {"error": "ctx_unavailable: no cached node to rebuild from"}
        inputs = self._cache._inputs.get(mac)
        if inputs is None:
            return {"error": "ctx_unavailable: no cached inputs to rebuild from"}
        try:
            ctx = self._context_service.build_for_node(node)
            # Mirror the cache's own node-builder call (view_model_cache.recompute_for_node):
            # node / now / node_id / name / sync_states / ctx -- no kind-specific kwargs.
            rebuilt_vm = builder(
                node=node,
                now=datetime.now(UTC),
                node_id=wid,
                name=inputs.name,
                sync_states=inputs.sync_states,
                ctx=ctx,
            )
        except Exception as e:  # noqa: BLE001 -- a builder failure must degrade, never crash the socket
            return {"error": f"ctx_unavailable: {type(e).__name__}: {e}"}
        return _diff_vms(_dump_vm(cached_vm), _dump_vm(rebuilt_vm))


def _dump_vm(vm: Any) -> dict[str, Any]:
    """JSON-safe dump of a Pydantic VM (mirrors view_model_cache._serialize_vm)."""
    if hasattr(vm, "model_dump"):
        try:
            return cast(dict[str, Any], vm.model_dump(mode="json"))
        except TypeError:
            return cast(dict[str, Any], vm.model_dump())
    return cast(dict[str, Any], dict(vm))


def _get_feature_names(node: Any) -> list[str]:
    """The node's set names."""
    if node is None:
        return []
    return list(getattr(node, "feature_set_names", []) or [])


def _count_sync_states(sync_states: Any) -> dict[str, int] | None:
    """Collapse the nested {feature_set: {prop: PropertySyncState}} map to
    per-status counts (e.g. {"SYNCED": 41, "PENDING": 2}). Returns None when
    no sync states were recorded for the node."""
    if not sync_states:
        return None
    counts: dict[str, int] = {}
    for props in sync_states.values():
        for state in props.values():
            status = getattr(state, "sync_status", None)
            name = getattr(status, "name", str(status))
            counts[name] = counts.get(name, 0) + 1
    return counts


def _diff_vms(cached: dict[str, Any], rebuilt: dict[str, Any]) -> dict[str, Any]:
    """Diff two serialized VMs, splitting stable vs. time-volatile fields.

    The ``changed`` bucket is the genuine "cache is stale" signal. last_seen /
    seconds_since_last_heard differ on every healthy rebuild and are bucketed
    ``volatile_changed``. The state chain ticks per-second countdowns every
    rebuild, so it is compared by its SEMANTIC projection (``semantic_state_chain``):
    a countdown-only delta is volatile, but a real transition (a link's
    state/label/cause) is reported as changed. Nested objects are reported whole.
    """
    changed: list[dict[str, Any]] = []
    volatile_changed: list[str] = []
    all_keys = set(cached) | set(rebuilt)
    time_volatile = time_volatile_fields()
    for key in sorted(all_keys):
        cval = cached.get(key)
        rval = rebuilt.get(key)
        if cval == rval:
            continue
        if key in ("stateChain", "state_chain"):
            if semantic_state_chain(cval) == semantic_state_chain(rval):
                volatile_changed.append(key)
            else:
                changed.append({"field": key, "cached": cval, "rebuilt": rval})
            continue
        if key in time_volatile:
            volatile_changed.append(key)
        else:
            changed.append({"field": key, "cached": cval, "rebuilt": rval})
    return {"changed": changed, "volatile_changed": volatile_changed}
