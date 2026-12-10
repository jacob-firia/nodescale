# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Open device-kind registration seam for the device aggregate.

Each :class:`DeviceTypeRegistration` binds a device *kind* to the sub-aggregate
registry a pack keeps for it and to the adapter that hands a poll's raw feature
data to that kind's sub-aggregate ``ingest``. The :class:`DeviceRegistry` pairs
each registration with a live sub-registry and iterates the pairs for routing,
reconciliation, teardown and assembly, so a kind is a table entry a pack
declares (``PackRegistration.device_registrations``), not an edit of the
aggregate. The core declares none: a product whose packs declare none keeps a
node per device and no sub-aggregate.

Single backing. A registration's discriminator set — the feature-set names
whose presence signals "this device has this kind" — is resolved from the
ROLES-backed registry in ``device_classification.py``
(``device_kind_discriminators``), which itself derives from the data model's
capability roles. No parallel literal table is introduced here; a registration
for a registered kind leaves ``discriminators=None`` and resolves lazily from
the roles.

Escape hatch. A pack kind whose behaviour does not fit the standardized
discriminator model declares a namespaced ``ext.<pack>.<capability>`` feature
set in the roles — surfaced automatically by ``discriminators_for`` when the
kind is a role — or, for a kind that is not a role at all, passes an explicit
``discriminators`` frozenset on its registration.

Iteration order is the order the registrations are given in (the packs' order,
then each pack's own), and it is the routing and teardown order, which matters
for a hybrid device that carries more than one kind's feature sets.

Unregistered kinds. A device whose reported feature sets match no registration
simply grows no sub-aggregate: ``ingest``/``_reconcile_sub_aggregates`` skip it,
never raise, and the device still lists (its Node is created regardless). The
paired *classification* sentinel lives on ``DeviceType`` — ``DeviceType`` of an
unregistered kind name resolves to ``DeviceType.UNKNOWN`` rather than raising
(fail loudly for missing *code*, degrade to ``unknown`` for *state*).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from src.core.devices.rules.device_classification import device_kind_discriminators

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from src.core.devices.node_domain import Node


class SubAggregateRegistry(Protocol):
    """The get/get_or_create/remove lifecycle every sub-aggregate registry exposes.

    A pack's registry satisfies it without an explicit base — the aggregate
    depends only on this shape.
    """

    def get(self, device_id: str) -> Any | None: ...
    def get_or_create(self, device_id: str) -> Any: ...
    def remove(self, device_id: str) -> None: ...


def _ingest_nothing(_sub_aggregate: Any, _raw_data: Mapping[str, Any]) -> None:
    """The default adapter: the sub-aggregate is created and given nothing."""


@dataclass(frozen=True)
class DeviceTypeRegistration:
    """One device kind's contribution to the aggregate's routing table.

    Attributes:
        kind: The device-kind name — a key of the ROLES-backed
            ``device_kind_discriminators()`` registry.
        ingest: Adapter ``(sub_aggregate, raw_data) -> None`` that merges a
            poll's raw feature data into this kind's sub-aggregate.
        discriminators: Explicit discriminator feature-set names, or ``None``
            to resolve from the roles by ``kind`` (single backing); a pack kind
            that is not a role provides its own set (the escape hatch).
        registry: Builds the kind's sub-aggregate registry, once per composed
            app. The composition root calls it; a registration without one
            cannot be bound.
        on_online_poll: Called with the device's sub-aggregate and its node
            after every successful poll of a device that has one, whether or
            not the poll carried this kind's feature sets: firmware suppresses
            unchanged readings, so an answered poll can confirm that the
            readings held are current.
    """

    kind: str = ""
    ingest: Callable[[Any, Mapping[str, Any]], None] = _ingest_nothing
    discriminators: frozenset[str] | None = None
    registry: Callable[[], SubAggregateRegistry] | None = None
    on_online_poll: Callable[[Any, Node], None] | None = None


def discriminators_for(registration: DeviceTypeRegistration) -> frozenset[str]:
    """Resolve the feature-set names whose presence identifies this kind.

    An explicit ``registration.discriminators`` wins (the escape hatch);
    otherwise the set is read from the ROLES-backed registry keyed by
    ``registration.kind`` — the single backing. An unknown kind resolves to the
    empty set (it can never positively match a poll) rather than raising.
    """
    if registration.discriminators is not None:
        return registration.discriminators
    return device_kind_discriminators().get(registration.kind, frozenset())


def with_new_registries(
    registrations: Iterable[DeviceTypeRegistration],
) -> list[tuple[DeviceTypeRegistration, SubAggregateRegistry]]:
    """Pair each registration with a fresh registry from its own factory, in order.

    Raises:
        ValueError: a registration has no ``registry`` factory, or two name one kind.
    """
    pairs: list[tuple[DeviceTypeRegistration, SubAggregateRegistry]] = []
    seen: set[str] = set()
    for registration in registrations:
        if registration.registry is None:
            raise ValueError(f"device registration {registration.kind!r} has no registry to build")
        if registration.kind in seen:
            raise ValueError(f"device kind {registration.kind!r} is registered twice")
        seen.add(registration.kind)
        pairs.append((registration, registration.registry()))
    return pairs
