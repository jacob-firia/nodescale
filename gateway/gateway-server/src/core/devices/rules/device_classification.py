# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Multi-capability device classification.

Single source of truth for the role <-> feature-set mapping in the gateway,
and the ROLES-backed **device-kind registry** (``device_kind_discriminators`` /
``classification_kind_discriminators``) that positively identifies each device
kind from the feature sets it reports. The registry's per-kind discriminator
sets are derived exclusively from ``get_registry().capability_roles``, never
from a per-kind list kept beside ROLES, which would drift from it.

Two vocabularies meet here and neither can move:

* the **canonical short role names** in the data model's ROLES (the
  reference application's ``envsensor``, and each pack's) — the wire contract
  shared with the firmware codegen;
* the **descriptive gateway kind names** (``env_sensor``, and each pack's) —
  what the REST API serves as ``deviceType`` and ``kind``, and what every API
  client reads.

The kind table below (``DeviceKind``) is the single bridge between them, and a
kind's two names may differ. Aligning the kind names to ROLES so the table
could be deleted was tried and reverted: it renamed published API values,
which is a breaking change for clients, to save one dict lookup. Every
ROLES-keyed call in this module therefore goes through the table.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING, Any

from src.core.devices.device_domain import DeviceType
from src.mesh import features_desc
from src.mesh.features_desc import OPTIONAL_SETS, get_registry

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from src.core.devices.node_domain import Node

    #: A node's reported data for one feature set, by the set's name, or None.
    FeatureData = Callable[[str], Mapping[str, Any] | None]


@dataclass(frozen=True)
class KindFlag:
    """A kind's boolean on the API: the filter that selects the kind's devices, and the field that says so.

    ``field`` is the snake-case name (``is_<kind>``): the query parameter that
    filters by the kind is its camel-case form, and so is the response field a
    pack's summary model declares for it. ``description`` describes the
    filter. ``short_name`` is the kind's value in a single-select kind filter
    (``deviceType``) and its key in that filter's counts.
    """

    field: str = ""
    description: str = ""
    short_name: str = ""

    @property
    def alias(self) -> str:
        """The camel-case form of ``field`` (``is_battery_powered`` -> ``isBatteryPowered``): its name on the wire."""
        head, *rest = self.field.split("_")
        return head + "".join(part.title() for part in rest)


@dataclass(frozen=True)
class DeviceKind:
    """One device kind: how the gateway names it, which role identifies it, and when it wins.

    ``kind`` is the descriptive, API-facing name (``deviceType``, a view model's
    ``kind``); ``role`` is the canonical ROLES name whose discriminator feature
    sets identify the kind on the wire. A device carrying several roles
    classifies as the kind with the lowest ``priority``.

    ``in_service_toggle`` says whether a node of the kind is put in and out of
    service (``node.commissioned`` and ``PATCH /nodes/{id}/commissioned``).
    A kind whose nodes have no such state declares False: the gateway refuses
    the toggle for it and shows no reported flag.

    ``in_service_moves_hardware`` says whether putting a node of the kind in
    service lets it move something (firmware that drives an actuator may refuse to
    until it is). Unset counts as yes, the safe answer: only a kind that declares False
    lets an agent put its nodes in service (the checklist's ``put-in-service``
    action, and ``PATCH /commissioned`` from an agent's session).

    ``flag`` gives the kind a boolean filter on the device, alarm and dashboard
    lists (``KindFlag``); a kind without one is filtered by ``role`` only.

    ``out_of_service`` reads the operator's out-of-service act from a node's
    reported feature sets (``FeatureData``): True when the operator has taken
    the device out of service, the one thing that leaves it out of the fleet
    tallies (``operational_rules``). It is asked of every node, so it answers
    False for a node that reports none of the sets it reads. Unset, the kind's
    devices are always in service.

    ``label`` is the kind's name in a sentence a person reads ("Soil
    probe"), where a list names each device's kind; unset, those lists name
    none.

    ``reports_battery`` says the kind's devices report a battery through the
    ``pwr`` set (``battery_kinds``), for the views a pack builds over batteries
    to ask which kinds they cover. Unset, the kind's devices report none.

    ``motion_source`` names a reported property whose change shows movement:
    a (feature set, property) pair whose accumulated value changes as a device
    of the kind moves. The node's motion
    (``Node.motion``) is that value's change from one applied poll to the
    next. Unset, the kind's devices report no motion.

    ``temperatures`` reads a node's latest temperatures, in degrees Celsius,
    from its reported feature sets (``FeatureData``): one value per channel,
    None for a channel with no reading. They feed the device's and the site's
    temperature trends and the device's temperature history. It is asked of
    every node, so it answers an empty list for a node that reports none of
    the sets it reads. Unset, the kind's devices report no temperatures.

    A pack registers its kinds with ``register_device_kinds`` when it is
    imported, before anything reads the table, and declares the same kinds in
    ``PackRegistration.device_kinds``.
    """

    kind: str
    role: str
    priority: int
    in_service_toggle: bool = True
    in_service_moves_hardware: bool | None = None
    flag: KindFlag | None = None
    out_of_service: Callable[[FeatureData], bool] | None = None
    label: str | None = None
    reports_battery: bool = False
    motion_source: tuple[str, str] | None = None
    temperatures: Callable[[FeatureData], list[float | None]] | None = None


# The core's own kinds: none. Every kind is a pack's (the reference
# application's environmental sensor is the demo pack's). UNKNOWN is
# deliberately never a kind: it is a sentinel, not a role, so looking it up
# raises KeyError instead of matching nothing quietly.
#
# A pack registers its kinds when it is imported, or declares them in
# ``PackRegistration.device_kinds``, which the app registers; a kind already
# here is accepted only when declared identically.
CORE_DEVICE_KINDS: tuple[DeviceKind, ...] = ()

_device_kinds: dict[str, DeviceKind] = {k.kind: k for k in CORE_DEVICE_KINDS}
_device_kinds_read = False


def register_device_kinds(kinds: Iterable[DeviceKind]) -> None:
    """Add the kinds a pack declares to the classification table.

    A kind already in the table must be declared exactly as it is there. A new
    kind needs a priority no other kind holds, and must join before anything
    reads the table: classification is cached once read, as the data model is.

    Raises:
        ValueError: a kind clashes with one in the table (its role or
            priority differs, or another kind holds its priority).
        RuntimeError: a new kind joins after the table was read.
    """
    for kind in kinds:
        known = _device_kinds.get(kind.kind)
        if known == kind:
            continue
        if known is not None:
            raise ValueError(f"device kind {kind.kind!r} is declared as {kind} but registered as {known}")
        holder = next((k for k in _device_kinds.values() if k.priority == kind.priority), None)
        if holder is not None:
            raise ValueError(f"device kind {kind.kind!r} takes priority {kind.priority}, held by {holder.kind!r}")
        if _device_kinds_read:
            raise RuntimeError(
                f"device kind {kind.kind!r} was registered after the device kinds were read: "
                "a pack's kinds join before anything classifies a device"
            )
        _device_kinds[kind.kind] = kind


def device_kinds() -> tuple[DeviceKind, ...]:
    """Every registered device kind, in classification order (lowest priority first)."""
    global _device_kinds_read
    _device_kinds_read = True
    return tuple(sorted(_device_kinds.values(), key=lambda k: k.priority))


def reset_device_kinds() -> None:
    """Return the table to the core's kinds, unread, and drop every discriminator cached from it.

    A process that composes another product (a test run building one app after
    another) starts its classification afresh and registers that product's
    packs' kinds again (``reset_to``); a gateway composes once and never calls
    this.
    """
    global _device_kinds, _device_kinds_read
    _device_kinds = {k.kind: k for k in CORE_DEVICE_KINDS}
    _device_kinds_read = False
    for cached in (
        _all_role_features,
        _always_on_features,
        role_discriminators,
        classification_kind_discriminators,
        device_kind_discriminators,
    ):
        cached.cache_clear()


def flagged_kinds() -> tuple[DeviceKind, ...]:
    """Every registered kind with a flag, in the order the kinds were registered.

    The order is the order the kind filters appear in, so a pack lists its
    kinds in the order it wants them shown, whatever their priorities.
    """
    global _device_kinds_read
    _device_kinds_read = True
    return tuple(k for k in _device_kinds.values() if k.flag is not None)


def motion_sources() -> tuple[tuple[str, str], ...]:
    """Each kind's motion source (``motion_source``), in classification order, each once."""
    return tuple(dict.fromkeys(k.motion_source for k in device_kinds() if k.motion_source is not None))


def device_temperatures(feature_data: FeatureData) -> list[float | None]:
    """A node's latest temperatures: the first kind's reading (``temperatures``) that has any.

    The kinds are asked in classification order; a node no kind reads a
    temperature from has none (an empty list).
    """
    for kind in device_kinds():
        if kind.temperatures is not None and (readings := kind.temperatures(feature_data)):
            return readings
    return []


def battery_kinds() -> tuple[str, ...]:
    """The kinds whose devices report a battery (``reports_battery``), in classification order."""
    return tuple(k.kind for k in device_kinds() if k.reports_battery)


def kind_label(kind: str | None) -> str | None:
    """The registered kind's ``label``, or None for an unknown kind or one without a label."""
    known = next((k for k in device_kinds() if k.kind == kind), None)
    return known.label if known is not None else None


def kind_flags(kind: str | None) -> dict[str, bool]:
    """Each flagged kind's field, True for this kind's and False for the others'."""
    return {k.flag.field: kind == k.kind for k in flagged_kinds() if k.flag is not None}


def registered_kind(device_type: str | None) -> DeviceKind | None:
    """The registered kind of this name, or None (not yet classified, or no pack declares it)."""
    return _device_kinds.get(device_type) if device_type is not None else None


def agent_may_put_in_service(device_type: str | None) -> bool:
    """Whether an agent may put a node of this kind in service: only when its kind
    declares a service state that moves no hardware. Unset means it may move some."""
    kind = registered_kind(device_type)
    return kind is not None and kind.in_service_toggle and kind.in_service_moves_hardware is False


def takes_service_state(device_type: str | None) -> bool:
    """Whether a node of this kind is put in and out of service.

    Only a kind that declares otherwise is refused. A node that has not yet
    said what it is takes it: absence of a role is not evidence of a kind
    without one, and refusing would block taking a real node out of service
    just after a restart, before its first poll.
    """
    kind = registered_kind(device_type)
    return kind is None or kind.in_service_toggle


def _role_of(kind: str) -> str:
    """The role of a registered kind. Raises KeyError for ``unknown`` or an unregistered kind."""
    return _device_kinds[kind].role


@cache
def _all_role_features() -> dict[str, frozenset[str]]:
    """Snapshot of {role_name: frozenset(feature_names)} from the canonical ROLES table."""
    return {role.name: frozenset(role.features) for role in get_registry().capability_roles}


@cache
def _always_on_features() -> frozenset[str]:
    """Feature-set names marked always_on in the canonical features_desc registry.

    Currently this is `node` and `pwr`; the function reads from the registry so
    new always_on entries are picked up automatically.
    """
    return frozenset(fs.name for fs in get_registry().feature_sets if fs.always_on)


@cache
def role_discriminators(role_name: str) -> frozenset[str]:
    """Return the features that uniquely identify this role.

    Computed by subtracting always-on features, the optional core sets (a
    capability any kind of node may carry, such as tagctl, never what kind it
    is) and features shared with any other role from the role's feature list. Strict supersets are skipped:
    a feature shared with a role that strictly contains this one (a role
    whose sets are another role's plus one of its own) is still a
    discriminator of the smaller role, because the superset is a
    composition, not a peer. The result is the minimal set of feature-set
    names that, if present in a poll, signal "this device has this role."

    Example: ``role_discriminators("envsensor") == {"envsns"}``.

    Raises:
        KeyError: if role_name is not present in the canonical ROLES table
            (in a build without some pack, that pack's roles have no
            discriminators instead).
    """
    all_roles = _all_role_features()
    if role_name not in all_roles:
        if not features_desc.ALL_PACKS_LOADED:
            # The role's pack is not in this build, so no device can carry
            # its sets: nothing identifies it.
            return frozenset()
        raise KeyError(f"unknown role {role_name!r}")
    own = all_roles[role_name]
    # Skip roles that are supersets of this role — they're specializations
    # (a variant carrying this role's features plus one of its own). Treating
    # them as disjoint "others" would subtract every one of this role's
    # features out of its discriminators and leave the empty set.
    others = frozenset().union(
        *(features for name, features in all_roles.items() if name != role_name and not features > own)
    )
    return own - others - _always_on_features() - frozenset(OPTIONAL_SETS)


# ---------------------------------------------------------------------------
# Device-kind registry (ROLES-backed)
# ---------------------------------------------------------------------------
# The single source of truth for "which feature sets positively identify each
# device kind." It replaced per-kind feature-set lists kept beside ROLES, which
# had drifted from it (ROLES shares a set across several roles, which the lists
# never modelled). Every discriminator flows from role_discriminators(), i.e.
# exclusively from features_desc.py:ROLES via get_registry().capability_roles
# (presets excluded).
#
# Contract (additive-only, provisional):
#   * ADDITIVE-ONLY. New device kinds and new feature sets may be ADDED to
#     ROLES; a shipped kind's name and the shape of its discriminator set are
#     the only things consumers may lean on. Renaming or narrowing an existing
#     kind is a breaking change: the enum values, the ROLES table and every
#     stored consumer move together, not through this path.
#   * PROVISIONAL. This registry carries NO stability guarantee until it has
#     been proven across several packs — treat it as an internal seam.
#   * ESCAPE HATCH. A future kind whose behaviour does not fit the standardized
#     discriminator model does NOT force a redesign: it declares a namespaced
#     feature set (an `ext.<pack>.<capability>` entry in ROLES) that this
#     registry surfaces as that kind's discriminator — the same per-integration
#     escape valve Home Assistant budgets for non-standardized behaviour.
#
# Classification hierarchy — a device reporting more than one role-bearing
# feature set (mock-net, transitional firmware) resolves to the FIRST kind here
# whose discriminators it carries: the order of ``device_kinds()``, by priority.
# A role that is a superset of a kind's role and that no kind names is not a
# classification kind of its own: it classifies as the kind it extends and is
# told apart via node_has_role.


@cache
def classification_kind_discriminators() -> tuple[tuple[str, frozenset[str]], ...]:
    """Ordered device-kind registry: ``((kind_name, discriminators), …)``.

    Order is the classification hierarchy (lowest priority first).
    ``kind_name`` is the kind's descriptive, API-facing name — because that
    is what every consumer of this registry
    keys by (the sub-aggregate map in ``device_aggregate.py``, the kind
    registrations, the ``kind`` field on the wire). The discriminators behind
    each name come from :func:`role_discriminators` through each kind's role,
    so the sole backing is still features_desc.py:ROLES.
    """
    return tuple((k.kind, role_discriminators(k.role)) for k in device_kinds())


@cache
def device_kind_discriminators() -> dict[str, frozenset[str]]:
    """The device-kind registry as a ``{kind_name: discriminators}`` lookup.

    Same ROLES-derived data as :func:`classification_kind_discriminators`,
    keyed by descriptive kind name for membership tests (sub-aggregate routing
    in ``device_aggregate.py``). Hierarchy/priority lives in the ordered form.
    """
    return dict(classification_kind_discriminators())


def node_has_role(node: Node, role_name: str) -> bool:
    """Return True iff the node has reported any of this role's discriminator features.

    A "role" is a canonical short name from shared/features_desc.py:ROLES
    (``envsensor``, and each pack's). For a descriptive kind name, use
    node_is_device_type instead.

    Multiple roles may be True for the same node (a hybrid device carries
    every role whose sets it reports).

    Backed by Node.has_feature, which returns True iff the feature set has
    been observed at least once in the current process. No timestamp gating
    in this module — staleness is a separate concern (deferred to a follow-up
    spec).

    Raises:
        KeyError: if role_name is not present in the canonical ROLES table.
    """
    return any(node.has_feature(name) for name in role_discriminators(role_name))


def node_is_device_type(node: Node, kind: str) -> bool:
    """Capability check addressed by a registered kind's descriptive name.

    Translates the kind to its canonical role name and delegates to
    node_has_role.

    Raises:
        KeyError: if the kind is ``unknown`` or no pack registers it.
    """
    return node_has_role(node, _role_of(kind))


# ---------------------------------------------------------------------------
# The open role map — the product-neutral successor to per-kind booleans
# ---------------------------------------------------------------------------
# Per-kind ``is_<kind>`` booleans in the core's response schemas named one
# pack's roles, so the OpenAPI of a product without that pack declared
# vocabulary it can never populate, and no amount of frontend work could
# remove a field the product-neutral contract declares.
#
# `roles_from_features` returns the same information keyed by canonical role
# name. On the wire it serializes as an open object, so the SCHEMA names no
# role at all — `additionalProperties: {type: boolean}` — while the VALUES
# enumerate whatever roles the running product's registry carries. One shape,
# every product, no per-product schema.
#
# It is also more truthful than per-kind booleans, which are mutually exclusive
# by construction (each compares one picked kind), so a hybrid would report one
# role and hide the rest. This reports every role whose discriminators the
# device actually carries, which is what `node_has_role` means.


def roles_from_features(feature_names: Iterable[str]) -> dict[str, bool]:
    """Map every canonical role to whether these feature sets carry it.

    Keys are the role names in shared/features_desc.py:ROLES; a role is
    present iff at least one of its discriminator features was observed. Takes
    feature names rather than a Node so response builders can call it with the
    `get_all_feature_data()` snapshot they already hold, and so the result is
    identical to the classification the same snapshot produces.
    """
    observed = frozenset(feature_names)
    return {role.name: bool(role_discriminators(role.name) & observed) for role in get_registry().capability_roles}


def role_for_kind(kind: str) -> str | None:
    """Translate a device-kind name to its canonical ROLE name, or None.

    The public face of the kind table, for the callers that hold a kind
    as a plain string (a ``device_type`` query parameter, a stored label) and
    need to build or read a ROLE-keyed map with it. Writing the kind name
    straight into a `roles` map is the mistake this exists to prevent: the two
    vocabularies differ for some kinds and not others, which is enough for
    such a map to look right in a test of one kind and be wrong in the field.

    Returns None for a name that is not a classification kind (including
    ``"unknown"``), so a caller can fall back rather than raise.
    """
    known = _device_kinds.get(kind)
    return known.role if known is not None else None


def role_matches(role_filter: str, roles: Mapping[str, bool]) -> bool:
    """Evaluate a ``role=`` filter value against a device's role map.

    A leading ``!`` negates: ``role=envsensor`` selects devices carrying the
    envsensor role, ``role=!envsensor`` selects every device that does not.

    Negation is what lets one open parameter replace the boolean pairs it
    supersedes. A positive role name cannot express "everything except this
    role", and at least one caller needs exactly that (an online/offline count
    of every device but one kind's). Without the prefix, generalising the
    filter would have narrowed what it can ask.

    An unknown role name is simply absent from the map, so it matches nothing
    positively and everything negatively — the same answer a role that no
    device happens to carry would give.
    """
    negate = role_filter.startswith("!")
    name = role_filter[1:] if negate else role_filter
    return roles.get(name, False) != negate


def kind_from_roles(roles: Mapping[str, bool]) -> str:
    """Resolve the registry-owned device ``kind`` from an open role map.

    Takes a map keyed by canonical ROLE names and returns a registered kind's
    descriptive, API-facing name — so the two sides are bridged through each
    kind's role rather than compared directly.

    The order is the classification order `classification_kind_discriminators`
    walks. A role no kind names is a composition
    rather than a primary kind and never decides the result: a device that
    carries it also carries the role of the kind it extends, and resolves to
    that kind.
    """
    for kind in device_kinds():
        if roles.get(kind.role):
            return kind.kind
    return DeviceType.UNKNOWN.value
