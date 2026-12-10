# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Device aggregate — runtime state managers.

Device (aggregate root per physical device) and DeviceRegistry
(read-through composition layer over per-concern registries).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from src.core.devices.aggregate.kind_registration import discriminators_for

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from src.core.devices.aggregate.kind_registration import DeviceTypeRegistration, SubAggregateRegistry
    from src.core.devices.device_domain import NodeIndex
    from src.core.devices.entities.expected_down import ExpectedDownStatus
    from src.core.devices.node_domain import Node, NodeRegistry
    from src.core.devices.use_cases.property_sync_manager import CommandsManager, PropertySyncManager

log = logging.getLogger(__name__)


class Device:
    """Aggregate root for a single physical device.

    Composes Node (connectivity + feature data), Commands (sync state),
    and any number of kind-specific sub-aggregates, one per kind a pack
    registers, held in a kind-keyed store.
    Read-through — does not own the sub-objects, just assembles them.

    Indexed by device_id (MAC address).
    """

    __slots__ = (
        "_commands",
        "_device_id",
        "_node",
        "_node_id",
        "_sub_aggregates",
    )

    def __init__(
        self,
        device_id: str,
        node: Node,
        *,
        commands: PropertySyncManager | None = None,
        node_id: str | None = None,
        sub_aggregates: Mapping[str, Any] | None = None,
    ) -> None:
        self._device_id = device_id
        self._node = node
        self._commands = commands
        self._node_id = node_id
        # Kind-keyed sub-aggregate store: DeviceRegistry assembles every
        # registered kind's sub-aggregate that exists for the device.
        self._sub_aggregates: dict[str, Any] = dict(sub_aggregates) if sub_aggregates else {}

    @property
    def device_id(self) -> str:
        return self._device_id

    @property
    def node(self) -> Node:
        return self._node

    @property
    def commands(self) -> PropertySyncManager | None:
        return self._commands

    def sub_aggregate(self, kind: str) -> Any | None:
        """Return the sub-aggregate of a registered kind for this device, or None."""
        return self._sub_aggregates.get(kind)

    @property
    def node_id(self) -> str | None:
        return self._node_id

    @property
    def is_online(self) -> bool:
        return self._node.is_online

    # -- Expected-down delegation (state lives in Node) -----------------------

    def is_expected_down(self) -> bool:
        """True when this device is within a gateway-initiated expected-down window."""
        return self._node.is_expected_down()

    def expected_down_status(self) -> ExpectedDownStatus | None:
        """Return the node's expected-down status, or None."""
        return self._node.expected_down_status()

    def mark_expected_down(
        self,
        deadline_epoch: float,
        cause: str,
        skip_from_epoch: float | None = None,
        set_at_epoch: float | None = None,
    ) -> None:
        """Delegate to node.mark_expected_down."""
        self._node.mark_expected_down(deadline_epoch, cause, skip_from_epoch, set_at_epoch)  # type: ignore[arg-type]

    def is_poll_suppressed(self) -> bool:
        """Delegate to node.is_poll_suppressed."""
        return self._node.is_poll_suppressed()

    def clear_expected_down(self) -> None:
        """Delegate to node.clear_expected_down."""
        self._node.clear_expected_down()


@dataclass(frozen=True)
class _BoundRegistration:
    """A :class:`DeviceTypeRegistration` paired with its live sub-registry.

    Built once at :class:`DeviceRegistry` construction. ``registry`` holds the
    concrete registry *object* (not a captured bound method) so that a caller
    which replaces ``registry.get_or_create`` after construction is still
    honoured — the method is resolved on every routing pass.
    """

    kind: str
    discriminators: frozenset[str]
    ingest: Callable[[Any, Mapping[str, Any]], None]
    registry: SubAggregateRegistry
    on_online_poll: Callable[[Any, Node], None] | None


def _bind(registration: DeviceTypeRegistration, registry: SubAggregateRegistry) -> _BoundRegistration:
    """Pair a registration with a live sub-registry, resolving its discriminators once."""
    return _BoundRegistration(
        kind=registration.kind,
        discriminators=discriminators_for(registration),
        ingest=registration.ingest,
        registry=registry,
        on_online_poll=registration.on_online_poll,
    )


class DeviceRegistry:
    """Read-through composition layer over per-concern registries.

    Assembles Device aggregates on the fly from all sub-registries.
    Provides the ``ingest()`` entry point for the poll pipeline.

    The per-kind sub-registries are bound to their device-kind registrations
    (``kind_registration.py``) at construction; ``ingest``, reconciliation,
    teardown and assembly all iterate the bound registrations, so a pack
    contributes a device kind's sub-aggregate by declaring a registration
    (``PackRegistration.device_registrations``), which the composition root
    pairs with a fresh registry (``with_new_registries``).
    """

    def __init__(
        self,
        node_registry: NodeRegistry,
        commands_manager: CommandsManager,
        node_index: NodeIndex,
        *,
        registrations: Iterable[tuple[DeviceTypeRegistration, SubAggregateRegistry]] = (),
    ) -> None:
        self._nodes = node_registry
        self._commands = commands_manager
        self._node_index = node_index
        node_registry.set_node_index(node_index)

        # Iteration order over the bound list is the routing/teardown priority:
        # the order the registrations were given in.
        self._registrations: list[_BoundRegistration] = [
            _bind(registration, registry) for registration, registry in registrations
        ]
        self._sub_registries: dict[str, SubAggregateRegistry] = {
            bound.kind: bound.registry for bound in self._registrations
        }

    @property
    def node_registry(self) -> NodeRegistry:
        return self._nodes

    @property
    def commands_manager(self) -> CommandsManager:
        return self._commands

    @property
    def node_index(self) -> NodeIndex:
        return self._node_index

    def sub_registry(self, kind: str) -> Any | None:
        """The sub-aggregate registry bound to this kind, or None when no pack registers it."""
        return self._sub_registries.get(kind)

    def get(self, device_id: str) -> Device | None:
        """Assemble a Device aggregate for a device_id, or None if unknown."""
        node = self._nodes.get(device_id)
        if node is None:
            return None

        # Assemble every registered kind's sub-aggregate that exists for this
        # device (pack-contributed kinds included), keyed by kind name.
        sub_aggregates = {
            registration.kind: sub_aggregate
            for registration in self._registrations
            if (sub_aggregate := registration.registry.get(device_id)) is not None
        }
        return Device(
            device_id=device_id,
            node=node,
            commands=self._commands._sync_managers.get(device_id),
            node_id=self._node_index.node_for(device_id),
            sub_aggregates=sub_aggregates,
        )

    def get_node(self, device_id: str) -> Node | None:
        """Get the domain Node aggregate directly (without wrapping in Device).

        Used by callers that need raw feature data access after ingestion
        (e.g. sync verification, NV capture in the ingestion observer callback).
        """
        return self._nodes.get(device_id)

    def get_by_node(self, node_id: str) -> Device | None:
        """Assemble a Device by node_id lookup."""
        device_id = self._node_index.device_for(node_id)
        if device_id is None:
            return None
        return self.get(device_id)

    def all(self) -> list[Device]:
        """Assemble Device aggregates for all known nodes."""
        return [device for node in self._nodes.all() if (device := self.get(node.device_id)) is not None]

    def remove(self, device_id: str) -> None:
        """Remove all per-concern in-memory state for *device_id* on delete.

        Delegates to each registered sub-registry (in registration order), then
        commands and the node index, and finally the mesh node — the mesh node last so
        callers that read the registry during cleanup see consistent state.
        ``unlink_device`` removes both directions of the MAC ↔ node_id index.
        """
        for registration in self._registrations:
            registration.registry.remove(device_id)
        self._commands.remove(device_id)
        self._node_index.unlink_device(device_id)
        self._nodes.remove(device_id)

    def ingest(
        self,
        device_id: str,
        raw_data: dict[str, dict[str, Any]] | None,
        *,
        status: str,
        poll_count: int,
        response_count: int,
        failed_polls: int,
        last_seen: float | None,
        uri: str | None,
        registered_at: float = 0.0,
        max_failed_polls: int = 3,
        next_poll_at: float | None = None,
        poll_interval_sec: float | None = None,
        mesh: str | None = None,
        link_mac: str | None = None,
        registrations_received: int = 0,
        registrations_repeated: int = 0,
        last_registration_at: float | None = None,
    ) -> Device | None:
        """Ingest a poll result into all registries.

        Central entry point for the poll pipeline:
        1. Updates Node connectivity + feature data
        2. Routes to type-specific registries based on feature sets present
        """
        node = self._nodes.get_or_create(device_id)

        # 1. Update connectivity
        node.update_connectivity(
            status=status,
            poll_count=poll_count,
            response_count=response_count,
            failed_polls=failed_polls,
            last_seen=last_seen,
            uri=uri,
            registered_at=registered_at,
            max_failed_polls=max_failed_polls,
            next_poll_at=next_poll_at,
            poll_interval_sec=poll_interval_sec,
            mesh=mesh,
            link_mac=link_mac,
            registrations_received=registrations_received,
            registrations_repeated=registrations_repeated,
            last_registration_at=last_registration_at,
        )
        # Rejoin signal: mark confirmed on first (and every
        # subsequent) successful online poll. Idempotent; cheap bool write.
        if status == "online":
            node.mark_confirmed()

        # 2. Merge feature set data into Node. The poll's own last_seen stamps
        # every property it carried, so connectivity and property ages read
        # off one clock.
        if raw_data:
            for feature_name, feature_data in raw_data.items():
                node.merge_feature_data(feature_name, feature_data, reported_at=last_seen)

            # 3. Route to type-specific registries (data-loading side).
            # Fires on the CURRENT poll's feature presence — needed to hand
            # the raw poll data to the sub-aggregates' own ingest methods.
            # Each bound registration's discriminator set comes from the
            # ROLES-backed registry (device_classification.py). A feature set
            # matching no registration routes nowhere and never raises.
            feature_names = set(raw_data.keys())
            for registration in self._registrations:
                if feature_names & registration.discriminators:
                    sub_aggregate = registration.registry.get_or_create(device_id)
                    registration.ingest(sub_aggregate, raw_data)

            # 4. Reconcile sub-aggregates against the node's ACCUMULATED set
            # (which may differ from this poll's keys if a reclassification
            # just happened in step 2 — see Node.merge_feature_data). This
            # tears down sub-aggregates whose role-features are no longer
            # present, so Node.device_type and sub-aggregate presence stay
            # consistent.
            self._reconcile_sub_aggregates(device_id, set(node.feature_set_names))

        # 4b. Motion memory: how far the device's reported motion value moved since
        # the previous applied poll. Outside the raw_data guard on purpose — an
        # empty diff means nothing changed, and "nothing changed" is a delta of
        # zero the resolver must see, not a stale delta from the poll before.
        if status == "online":
            node.observe_motion(observed_at=last_seen)

        # 5. Every answered poll, whatever its diff carried: each kind's hook
        # sees its sub-aggregate, so a kind whose firmware suppresses unchanged
        # readings can mark the ones it holds as current.
        if status == "online":
            for registration in self._registrations:
                if registration.on_online_poll is None:
                    continue
                sub_aggregate = registration.registry.get(device_id)
                if sub_aggregate is not None:
                    registration.on_online_poll(sub_aggregate, node)

        return self.get(device_id)

    def _reconcile_sub_aggregates(self, device_id: str, feature_names: set[str]) -> None:
        """Tear down sub-aggregates whose role-features are absent from the node.

        Pure teardown — creation is handled by the per-poll routing loop in
        :meth:`ingest` so that the freshly-arrived feature data is also handed
        to the sub-aggregate's own ``ingest`` method on the same poll. This
        method runs after that loop and removes any sub-aggregate whose
        role-features no longer appear in the node's accumulated feature set.

        Iterates the bound registrations, so every registered kind's
        sub-aggregate is reconciled the same way.

        Triggered by re-registration: when the operator-visible
        ``Node._needs_reclassification`` flag is set and the next poll
        replaces the accumulated set, this method drops the now-orphaned
        sub-aggregates so :func:`derive_device_type` and sub-aggregate
        presence agree.
        """
        for registration in self._registrations:
            if not (feature_names & registration.discriminators) and registration.registry.get(device_id) is not None:
                registration.registry.remove(device_id)
