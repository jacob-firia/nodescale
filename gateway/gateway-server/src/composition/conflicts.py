# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Refuse a composition in which two packs claim the same thing.

Settling a clash silently would mean guessing: the first pack's settings model
or site rollup winning, the first pack's diagnostic command answering, the last
pack's exception handler, firmware receiver role or provided service replacing
the one before it, and a second view-model variant of a kind already served, or
a second route at a method and path already mounted, added where no request
could reach it. Each is a mistake in a product's pack list, and a guess would
hide it: the product would run with one pack's behaviour and no sign the
other's was gone. So startup stops and names every clash at once.

What a pack may share: a device kind, an alarm catalog or a mock verb declared
exactly as already registered is accepted where it is registered.
"""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING, Any, TypeVar

from src.composition.errors import PackConflictError
from src.composition.response_models import RESPONSE_MODEL_SLOTS
from src.composition.route_clashes import check_routes
from src.core.gateway.display_units import CORE_DISPLAY_UNIT_FIELDS
from src.core.gateway.status_rows import CORE_STATUS_ROW_KEYS

if TYPE_CHECKING:
    from collections.abc import Hashable, Iterable, Mapping

    from src.composition.contract import PackRegistration

__all__ = ["PackConflictError", "check_composition", "check_provided", "check_routes", "composition_conflicts"]


K = TypeVar("K", bound="Hashable")


def _shared(claims: Iterable[tuple[K, str]]) -> dict[K, list[str]]:
    """Each key claimed more than once, with the claimants in composition order."""
    owners: dict[K, list[str]] = defaultdict(list)
    for key, owner in claims:
        owners[key].append(owner)
    return {key: who for key, who in owners.items() if len(who) > 1}


def _names(owners: list[str]) -> str:
    return " and ".join(owners)


def _view_model_kind(variant: type[Any]) -> Any:
    field = getattr(variant, "model_fields", {}).get("kind")
    return getattr(field, "default", variant)


def composition_conflicts(packs: Iterable[PackRegistration]) -> list[str]:
    """Every clash between the packs' declarations, in a stable order; empty when there is none."""
    packs = list(packs)
    clashes: list[str] = []

    for pack_id, owners in _shared((p.id, p.id) for p in packs).items():
        clashes.append(f"pack id {pack_id!r} is composed {len(owners)} times")

    owners = [p.id for p in packs if p.site_rollup is not None]
    if len(owners) > 1:
        clashes.append(f"site_rollup is set by {_names(owners)}; one pack at most may set it")

    owners = [p.id for p in packs if p.install_feature_set is not None]
    if len(owners) > 1:
        clashes.append(f"install_feature_set is set by {_names(owners)}; one pack at most may set it")

    owners = [p.id for p in packs if p.broadcast_status_provider is not None]
    if len(owners) > 1:
        clashes.append(f"broadcast_status_provider is set by {_names(owners)}; one pack at most may set it")

    for slot, owners in _shared((slot, p.id) for p in packs for slot in p.response_models).items():
        clashes.append(f"response model slot {slot!r} is filled by {_names(owners)}; one pack at most may fill it")
    slots = ", ".join(sorted(RESPONSE_MODEL_SLOTS))
    clashes.extend(
        f"pack {p.id!r} fills response model slot {slot!r}, which the core does not serve; the slots are {slots}"
        for p in packs
        for slot in sorted(set(p.response_models) - set(RESPONSE_MODEL_SLOTS))
    )

    for name, owners in _shared((name, p.id) for p in packs for name in p.diag_handlers).items():
        clashes.append(f"diagnostic command {name!r} is declared by {_names(owners)}")

    for exc_type, owners in _shared((exc, p.id) for p in packs for exc, _ in p.exception_handlers).items():
        clashes.append(f"exception {exc_type.__name__} is handled by {_names(owners)}")

    for app_name, owners in _shared((name, p.id) for p in packs for name in p.app_hold_effects).items():
        clashes.append(f"the safe hold of application {app_name!r} is described by {_names(owners)}")

    for unit_field, owners in _shared((unit.field, p.id) for p in packs for unit in p.display_units).items():
        clashes.append(f"display unit {unit_field!r} is given by {_names(owners)}")
    clashes.extend(
        f"pack {p.id!r} gives display unit {unit.field!r}, which is the core's"
        for p in packs
        for unit in p.display_units
        if unit.field in CORE_DISPLAY_UNIT_FIELDS
    )
    for row_key, owners in _shared((row.key, p.id) for p in packs for row in p.status_rows).items():
        clashes.append(f"status row {row_key!r} is given by {_names(owners)}")
    clashes.extend(
        f"pack {p.id!r} gives status row {row.key!r}, which is the core's"
        for p in packs
        for row in p.status_rows
        if row.key in CORE_STATUS_ROW_KEYS
    )

    clashes.extend(_role_clashes(packs))
    clashes.extend(_variant_clashes(packs))
    clashes.extend(_builder_clashes(packs))
    return clashes


def _role_clashes(packs: list[PackRegistration]) -> list[str]:
    roles: dict[str, list[tuple[str, Mapping[str, str]]]] = defaultdict(list)
    for p in packs:
        for role, first in p.multicast_fota_roles.items():
            roles[role].append((p.id, first))
    return [
        f"multicast receiver role {role!r} is declared differently by {_names([owner for owner, _ in claims])}"
        for role, claims in roles.items()
        if len({tuple(sorted(first.items())) for _, first in claims}) > 1
    ]


def _variant_clashes(packs: list[PackRegistration]) -> list[str]:
    # The same class listed twice is one variant; two classes of one kind would
    # leave the discriminated union unable to tell them apart.
    variants: dict[Any, dict[type[Any], str]] = defaultdict(dict)
    for p in packs:
        for variant in p.view_model_variants:
            variants[_view_model_kind(variant)].setdefault(variant, p.id)
    return [
        f"view-model kind {kind!r} has more than one variant: "
        + ", ".join(f"{cls.__name__} ({owner})" for cls, owner in classes.items())
        for kind, classes in variants.items()
        if len(classes) > 1
    ]


def _builder_clashes(packs: list[PackRegistration]) -> list[str]:
    from src.core.devices.rules.pack_view_builders import CORE_BUILT_KINDS

    composed = {_view_model_kind(v) for p in packs for v in p.view_model_variants}
    clashes = [
        f"view-model kind {kind!r} is built by {_names(owners)}"
        for kind, owners in _shared((kind, p.id) for p in packs for kind in p.view_model_builders).items()
    ]
    for p in packs:
        for kind in p.view_model_builders:
            if kind in CORE_BUILT_KINDS:
                clashes.append(f"{p.id} builds view-model kind {kind!r}, which the core builds")
            elif kind not in composed:
                clashes.append(f"{p.id} builds view-model kind {kind!r}, whose variant no composed pack adds")
    return clashes


def check_composition(packs: Iterable[PackRegistration]) -> None:
    """Raise ``PackConflictError`` naming every clash between the packs' declarations."""
    clashes = composition_conflicts(packs)
    if clashes:
        raise PackConflictError(clashes)


def check_provided(provided_by: Iterable[tuple[str, Mapping[str, Any]]]) -> None:
    """Raise ``PackConflictError`` when two packs provide the core the same named service.

    ``provided_by`` pairs each pack's id with the services one of its lifespan
    builders provided, at its start or late. A pack may provide a name again.
    """
    claims = dict.fromkeys((port, pack_id) for pack_id, provided in provided_by for port in provided)
    clashes = [f"core service {port!r} is provided by {_names(owners)}" for port, owners in _shared(claims).items()]
    if clashes:
        raise PackConflictError(clashes)
