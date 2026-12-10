# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Twin-side view-model cache.

Holds assembled per-device `NodeViewModel` instances keyed by node id
(a pack's variant carries its own sub-model inside the union VM). Recomputed on:

  - **Per-node ingest** — `recompute_for_node(node, ctx)` after a CoAP
    poll updates the device's `Node` aggregate.
  - **Gateway-context change** — `recompute_all(ctx)` after a fleet-wide
    state boundary (a fleet-wide mode, hold or policy a pack's context
    carries changes).
  - **Freshness sweep** — `recompute_stale_quality(ctx)` every 20 s rebuilds
    only the devices whose `quality` tier flipped with no new ingest.

Reads (`get_node_vm`, `all_node_vms`) are O(1) dict accesses; API
handlers return them directly without any per-request VM assembly. Clients poll those
reads, so every recompute above is what makes the next GET current: drop one
and a fleet-wide state change, a pending write or a silent device's aging `quality`
never reaches the screen.

Every rebuild replaces the cached VM, so what a GET serves is always the
newest build: ``lastSeen`` is the time of the device's last poll, not of its
last state change. Whether the rebuild *changed* the device is a separate
question, answered by the change key (the VM less its REQUEST_TIME fields, see
``_stable_vm_key`` and ``vm_field_classes``). Each recompute returns the MACs
whose VM changed by that measure.

``version`` is the cache's change token: it moves exactly when what the cache
serves changes, at the three places that can happen (a row moving from its MAC
key to its node id, a changed VM being stored, an eviction), and
``on_change`` listeners hear the MAC at each of them. A fleet answer memoized
over the cached VMs keys on ``version``, so it must never move on a poll that
changed nothing, and never stay put across a change it serves.

``encoded_page`` serves the device list from each stored VM's JSON, encoded
once per stored object and reused by every read until a rebuild replaces it
(see ``_json_of``).

In-memory only. Lost on gateway restart; rebuilt from the next poll
cycle (~5s default polling). Memory footprint at 600 devices: ~1-2 MB.

The `node_vm_builder` is injected at construction time so the cache stays a
pure state-holder — testable without importing the real builder, and the
production wiring picks the canonical `build_node_view_model` function from
the rules layer.

Per-node inputs (friendly name, alarm-count, node status,
etc.) are bundled into a frozen ``VMBuildInputs`` dataclass and stored
per MAC. ``recompute_all`` replays the cached inputs verbatim so a
fleet-wide context change can never blank a per-node field. Adding a
new input is a single-point change — extend ``VMBuildInputs`` and every
caller becomes a type error until it passes the new field.

Pure-Python core module. Holds no I/O, takes inputs as function
parameters, exercisable in pure unit tests. The cache is derived on the
twin side: every entry is rebuilt from the node aggregate and the gateway
context.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from itertools import islice
from typing import TYPE_CHECKING, Any, cast

from src.core.devices.aggregate.vm_build_inputs import VMBuildInputs
from src.core.devices.rules.freshness import node_quality
from src.core.devices.rules.vm_field_classes import VM_FIELD_CLASSES, changed_paths, snake, strip
from src.core.shared import clock, read_path_meter
from src.core.shared.state_chain_key import semantic_state_chain

if TYPE_CHECKING:
    from datetime import datetime

    from src.core.devices.node_domain import Node
    from src.core.devices.rules.extract_snapshot import GatewayContext
    from src.core.devices.rules.node_view_model_base import NodeViewModelBase


NodeVMBuilder = Callable[..., "NodeViewModelBase"]
ChangeListener = Callable[[str], None]

#: Distinct field paths ``field_changes`` keeps a count for. The schema has a
#: few hundred leaves, so this holds every one in practice; the cap is only
#: there so a dict-valued field with unbounded keys cannot grow it forever.
_FIELD_CHANGE_KEYS = 512
NodeContext = Callable[["Node"], "GatewayContext"]
"""Builds one device's context (the fleet base plus what is known of that device)."""

log = logging.getLogger(__name__)

# Module-level singleton so the recompute_for_node default doesn't construct
# a fresh instance per call (ruff B008). VMBuildInputs is a frozen dataclass,
# so sharing this instance across all calls is safe.
_DEFAULT_INPUTS = VMBuildInputs()


class ViewModelCache:
    """Single authoritative store for assembled view models."""

    def __init__(
        self,
        node_vm_builder: NodeVMBuilder | None = None,
    ) -> None:
        # Keyed by node_id (e.g. "node-tst_node-1") so the route handler
        # can look up directly with the configured node identifier. Falls back
        # to the node MAC when no node_id is supplied to recompute_for_node.
        self._node_vms: dict[str, NodeViewModelBase] = {}
        # MAC -> the key that MAC's row currently occupies in _node_vms.
        # A node polled before its node config arrives is keyed by its MAC,
        # and the key changes to the node_id the moment the config lands.
        # Without this, the old key is orphaned: the MAC-keyed row stays in the
        # list forever, frozen at its last pre-config poll, and the fleet is
        # served two rows for one device.
        self._vm_keys: dict[str, str] = {}
        self._cached_nodes: dict[str, Node] = {}
        # Per-MAC inputs from the last per-node ingest. recompute_all replays
        # these verbatim so a fleet-wide context change can never blank a
        # per-node field. See VMBuildInputs for the field set.
        self._inputs: dict[str, VMBuildInputs] = {}
        self._node_vm_builder = node_vm_builder
        # node-VM key -> the change key of the VM stored there. Kept so a
        # rebuild compares against it instead of re-serializing the old VM.
        self._stable_keys: dict[str, Any] = {}
        self._version = 0
        self._listeners: list[ChangeListener] = []
        # Why the version moved, by field: see field_changes.
        self._field_changes: dict[str, int] = {}
        # node-VM key -> (the VM object, its JSON). Valid only while that
        # object is the one stored under the key; see _json_of.
        self._encoded: dict[str, tuple[NodeViewModelBase, bytes]] = {}

    # ------------------------------------------------------------------
    # Change token
    # ------------------------------------------------------------------

    @property
    def version(self) -> int:
        """Moves once for every change to what the cache serves; never otherwise.

        Monotonic within a process and not durable across a restart: it is a
        change token, not an identity.
        """
        return self._version

    def on_change(self, listener: ChangeListener) -> None:
        """Call *listener* with the device MAC each time ``version`` moves.

        Listeners run synchronously, in the order they were added. One that
        raises is logged and costs neither the store nor the listeners after it.
        """
        if listener not in self._listeners:
            self._listeners.append(listener)

    @property
    def field_changes(self) -> dict[str, int]:
        """How many version moves each field took part in, since start-up.

        Keyed by registry path (``isOnline``, ``driftAlarms[].desiredValue``);
        ``(new)`` counts a device's first row and ``(removed)`` a row that went.
        A field whose count tracks the poll count is changing on most polls, and
        so costing every answer keyed on ``version`` its memo. Bounded: past
        ``_FIELD_CHANGE_KEYS`` distinct paths, the rest count under ``(other)``.
        """
        return dict(self._field_changes)

    def _count_fields(self, paths: list[str]) -> None:
        for path in paths:
            if path not in self._field_changes and len(self._field_changes) >= _FIELD_CHANGE_KEYS:
                path = "(other)"
            self._field_changes[path] = self._field_changes.get(path, 0) + 1

    def _changed(self, mac: str) -> None:
        self._version += 1
        for listener in self._listeners:
            try:
                listener(mac)
            except Exception:
                log.exception("View-model cache change listener %r failed for %s", listener, mac)

    # ------------------------------------------------------------------
    # Read accessors
    # ------------------------------------------------------------------

    def get_node_vm(self, mac: str) -> NodeViewModelBase | None:
        return self._node_vms.get(mac)

    def all_node_vms(self) -> list[NodeViewModelBase]:
        return list(self._node_vms.values())

    def encoded_page(self, offset: int, limit: int) -> tuple[list[bytes], int]:
        """The JSON of the cached VMs ``all_node_vms()[offset:offset + limit]``, and the total.

        Each item is the VM serialized as a FastAPI response model would be
        (by alias, nulls kept), so a page can be joined from these bytes
        without encoding the unchanged devices again.
        """
        page = islice(self._node_vms.items(), offset, offset + limit)
        return [self._json_of(key, vm) for key, vm in page], len(self._node_vms)

    def _json_of(self, key: str, vm: NodeViewModelBase) -> bytes:
        """*vm*'s JSON, encoded at most once while it is the VM stored at *key*.

        Encoded on first read, not on store. Every rebuild is stored (one per
        poll per device, and the whole fleet on a context change), and most are
        replaced by the next poll before any screen reads them when no tab is
        open; encoding at store would pay for all of them, inside a fleet-wide
        rebuild that already blocks the event loop. On first read, each stored
        object costs at most one encode, shared by every tab that reads it.

        The entry is keyed on the object's identity, so a replaced VM can never
        serve the bytes of the one before, and the stores and evictions drop
        the entry as well so a replaced VM is not kept alive by it. The VM
        models are frozen, so the stored object cannot change under its bytes.
        A variant whose JSON depends on when it is serialized (``encodes_per_read``)
        is encoded on every read instead.
        """
        if vm.encodes_per_read:
            read_path_meter.count(read_path_meter.VM_ENCODE)
            return vm.__pydantic_serializer__.to_json(vm)
        entry = self._encoded.get(key)
        if entry is not None and entry[0] is vm:
            return entry[1]
        data = vm.__pydantic_serializer__.to_json(vm)
        read_path_meter.count(read_path_meter.VM_ENCODE)
        self._encoded[key] = (vm, data)
        return data

    def evict(self, mac: str) -> None:
        """Remove all cached state for *mac* on delete.

        ``_node_vms`` is keyed by node_id for configured devices and by
        MAC before that. Popping only the *current* key would leave a row behind
        for a device that changed keys mid-life, so every key this MAC could
        occupy is purged — the tracked one, the one its inputs name, and the MAC
        itself.
        """
        inputs = self._inputs.pop(mac, None)
        self._cached_nodes.pop(mac, None)
        keys = {mac, self._vm_keys.pop(mac, None)}
        if inputs is not None:
            keys.add(inputs.node_id)
        removed = False
        for key in keys:
            if key is None:
                continue
            self._stable_keys.pop(key, None)
            self._encoded.pop(key, None)
            if self._node_vms.pop(key, None) is not None:
                removed = True
        if removed:
            self._count_fields(["(removed)"])
            self._changed(mac)

    # ------------------------------------------------------------------
    # Recompute — per-node (a node's poll)
    # ------------------------------------------------------------------

    def recompute_for_node(
        self,
        node: Node | None,
        ctx: GatewayContext,
        *,
        inputs: VMBuildInputs = _DEFAULT_INPUTS,
        now: datetime | None = None,
    ) -> list[str]:
        """Rebuild and store the VM for one node.

        Returns ``[mac]`` when the rebuild changed the VM's change key (and so
        moved ``version``), else ``[]``.

        ``inputs.node_id`` is the configured node identifier (e.g.
        ``"node-tst_node-1"``).  When omitted the node's MAC is used as
        both the VM identifier and the cache key.  The route handler at
        ``GET /api/v1/devices/{id}/view-model`` looks up by ``node_id``,
        so the two values must agree.
        """
        if node is None:
            return []

        changed: list[str] = []
        mac = node.device_id
        ts_now = now if now is not None else clock.now()
        # The effective key for the node-VM dict; falls back to MAC when no
        # node_id is available (e.g. during unit tests or before commissioning).
        effective_wid = inputs.node_id if inputs.node_id is not None else mac

        # One device, one row. When the node config lands, this MAC's row
        # *moves* from the MAC key to the node_id key — it does not gain a
        # sibling. Done before the rebuild so the stale row goes even if the
        # builder is not wired.
        previous_wid = self._vm_keys.get(mac)
        if previous_wid is not None and previous_wid != effective_wid:
            self._stable_keys.pop(previous_wid, None)
            self._encoded.pop(previous_wid, None)
            if self._node_vms.pop(previous_wid, None) is not None:
                self._count_fields(["(removed)"])
                self._changed(mac)
        self._vm_keys[mac] = effective_wid

        if self._node_vm_builder is not None:
            new_node_vm = self._node_vm_builder(
                node=node,
                now=ts_now,
                node_id=effective_wid,
                name=inputs.name,
                sync_states=inputs.sync_states,  # drift alarms
                ctx=ctx,  # rich fleet context -> a pack's sub-model resolves like the device endpoint
                active_alarm_count=inputs.active_alarm_count,
                has_unacknowledged=inputs.has_unacknowledged,
                node_status=inputs.node_status,
                is_detached=inputs.is_detached,
            )
            # Stored whatever the change key says: the REQUEST_TIME fields it
            # leaves out are still served, and only the newest build has them
            # right. The key decides only whether this rebuild is a change.
            new_key = _stable_vm_key(new_node_vm)
            is_first = effective_wid not in self._node_vms
            self._node_vms[effective_wid] = new_node_vm
            self._encoded.pop(effective_wid, None)
            if is_first or new_key != self._stable_keys.get(effective_wid):
                self._count_fields(
                    ["(new)"] if is_first else changed_paths(self._stable_keys.get(effective_wid), new_key)
                )
                self._stable_keys[effective_wid] = new_key
                read_path_meter.count(read_path_meter.VM_STORE)
                changed.append(mac)
                self._changed(mac)

        self._cached_nodes[mac] = node
        self._inputs[mac] = inputs

        return changed

    # ------------------------------------------------------------------
    # Recompute — fleet-wide (a site-context change or a fleet-wide command)
    # ------------------------------------------------------------------

    def recompute_all(
        self,
        ctx: GatewayContext,
        *,
        now: datetime | None = None,
        node_context: NodeContext | None = None,
    ) -> list[str]:
        """Rebuild VMs for every MAC currently in the cache.

        Fires on event boundaries (a fleet-wide mode, hold, connectivity or
        policy change in the context the packs build). These are
        minutes-to-hours apart, not every poll. It blocks the event loop for
        the whole rebuild: about a second for a couple of hundred rows on an armv7
        gateway.

        Cold-start scenario: if the cache is empty (no poll has happened
        yet), this is a no-op. The next per-node ingest will build VMs
        with the current context anyway.

        ``node_context`` builds each device's own context from the fleet-wide
        ``ctx``, as its poll does: when it was last heard, its pending writes.
        Without it every device is rebuilt against ``ctx`` alone.

        Returns the MACs whose cached VM changed.
        """
        changed: list[str] = []
        for mac in list(self._cached_nodes.keys()):
            node = self._cached_nodes.get(mac)
            inputs = self._inputs.get(mac, VMBuildInputs())
            changed.extend(self.recompute_for_node(node, _context_for(node, ctx, node_context), inputs=inputs, now=now))
        return changed

    # ------------------------------------------------------------------
    # Recompute — freshness tier flips (the periodic sweep)
    # ------------------------------------------------------------------

    def recompute_stale_quality(
        self,
        ctx: GatewayContext,
        *,
        now: datetime | None = None,
        node_context: NodeContext | None = None,
    ) -> list[str]:
        """Rebuild only the VMs whose freshness tier has flipped since they were built.

        A silent device gets no ingest, so nothing else rebuilds its VM when it
        ages good -> stale or goes offline. Checking the tier costs a clock read
        per node, where a rebuild costs several milliseconds on the Pi, so the
        sweep never rebuilds a VM whose tier still holds.

        A node polled since its VM was built already has the current tier, so in
        steady state this rebuilds nothing. ``node_context`` is as for
        ``recompute_all``. Returns the MACs whose cached VM changed.
        """
        changed: list[str] = []
        for mac, node in list(self._cached_nodes.items()):
            vm = self._node_vms.get(self._vm_keys.get(mac, mac))
            if vm is not None and vm.quality == node_quality(node):
                continue
            inputs = self._inputs.get(mac, VMBuildInputs())
            changed.extend(self.recompute_for_node(node, _context_for(node, ctx, node_context), inputs=inputs, now=now))
        return changed


def _context_for(node: Node | None, ctx: GatewayContext, node_context: NodeContext | None) -> GatewayContext:
    """One device's context for a fleet-wide rebuild, or the fleet context.

    A device whose context cannot be built is rebuilt against the fleet
    context rather than skipped: a fleet-wide change must still reach
    it, and the per-device detail returns on its next poll.
    """
    if node is None or node_context is None:
        return ctx
    try:
        return node_context(node)
    except Exception:
        log.exception("Per-device context failed for %s; rebuilding with the fleet context", node.device_id)
        return ctx


def _serialize_vm(vm: Any) -> dict[str, Any]:
    """Convert a Pydantic VM to a JSON-safe dict for the change key."""
    if hasattr(vm, "model_dump"):
        try:
            return cast(dict[str, Any], vm.model_dump(mode="json"))
        except TypeError:
            return cast(dict[str, Any], vm.model_dump())
    return cast(dict[str, Any], dict(vm))


def time_volatile_fields() -> frozenset[str]:
    """The field names the change key removes whole at a view-model level.

    What leaves the key is decided field by field in the change-class registry
    (``vm_field_classes``): its REQUEST_TIME paths, as one tree that applies at
    the variant's top level and inside each sub-model a pack classifies. These
    are that tree's leaves at a level, for the diag rebuild diff.
    """
    return frozenset(k for k, v in VM_FIELD_CLASSES.strip_tree.items() if v is None)


def _strip_emit_volatile(d: dict[str, Any]) -> None:
    """In-place: drop the REQUEST_TIME fields and semantically project the state chain.

    Applied to a serialized VM dict and to each sub-model dict a pack
    classifies. Nested blocks are replaced by stripped copies, never mutated.
    The state chain is projected by ``semantic_state_chain``, which also drops
    the countdown keys inside each link's free-form ``metadata``, so a
    chain-only transition still counts as a change while its countdowns do not.
    """
    stripped = strip(d, VM_FIELD_CLASSES.strip_tree)
    d.clear()
    d.update(stripped)
    for chain_key in ("stateChain", "state_chain"):
        if chain_key in d:
            d[chain_key] = semantic_state_chain(d[chain_key])


def _stable_vm_key(vm: Any) -> dict[str, Any] | None:
    """Return a serialized VM dict reduced to its change-significant content.

    Returns None when vm is None (no prior cached value), so
    ``_stable_vm_key(new) != _stable_vm_key(old)`` is True on first ingest and
    whenever a field outside REQUEST_TIME changed, including a chain-only
    transition.

    A pack's variant may embed a sub-model that carries fields of its own and
    the shared ones again; the same strip runs on each sub-model dict the
    packs classify, or its countdowns and freshness fields would move the
    VM's key on every poll.
    """
    if vm is None:
        return None
    d = _serialize_vm(vm)
    if not isinstance(d, dict):
        return d
    _strip_emit_volatile(d)
    for name in VM_FIELD_CLASSES.sub_models:
        for key in (snake(name), name):
            embedded = d.get(key)
            if isinstance(embedded, dict):
                embedded = dict(embedded)
                _strip_emit_volatile(embedded)
                d[key] = embedded
    return d
