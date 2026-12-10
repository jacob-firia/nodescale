# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The one definition of "administratively enabled", and the two fleet rosters built on it.

An administratively enabled device is one the site is relying on. Exactly one thing takes a
device out of that set: **the operator's recorded act**, which each device kind defines for
itself (``DeviceKind.out_of_service``, read from the node's reported feature sets). The
operator has declared the device out of service; counting its faults and alarms against the
site is counting a problem they have already acknowledged and chosen to defer.

Nothing else excludes. A state the device's own firmware forced, or a reported flag that is
not an operator's declaration, is the device speaking and keeps it counting; a kind that
defines no out-of-service act is always in service, and so is a device whose kind has not
reported the sets its act is read from.

Two rules govern how the rest of the system uses this:

1. **A view model is never stripped.** Exclusion decides which devices a fleet
   aggregation *iterates*, never what a device reports about itself. A parked
   device still carries its own alarm count, its own status, its own history.
2. **Device-scoped reads never filter.** A device's own detail page — its
   overview alarm card, its alarms tab — is that device's personal record and
   shows everything, parked or not. Filtering belongs to fleet-scoped queries
   alone, where the question is "how is the site doing?" rather than "what is
   wrong with this device?".

Pure leaf module: no I/O.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, TypeVar

from src.core.devices.rules.device_classification import device_kinds, takes_service_state

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping


def resolve_commissioned(raw: object, *, device_type: str | None) -> bool | None:
    """The commissioned flag as reported, for *display* — or None.

    This feeds the ``is_commissioned`` field on the view model and nothing
    else: the flag does not decide service state. Taking a node out of service
    is its own act, which works from every state, so clearing this flag is
    never the way to do it.

    Two things collapse to None, and they are different absences that want the
    same answer: a device whose firmware predates the flag reports nothing, and
    a device kind the flag does not apply to reports false forever (it lives in
    the shared ``node`` set, but a kind may declare it has no service state:
    ``DeviceKind.in_service_toggle``).

    device_type is only used to recognise the second case. Any other kind, or a
    device that has not yet said what it is, has its reported value honoured —
    absence of a role is not evidence of a kind without one.
    """
    if raw is None or not takes_service_state(device_type):
        return None
    return bool(raw)


def is_out_of_service(feature_data: Callable[[str], Mapping[str, Any] | None]) -> bool:
    """Whether the operator has taken this device out of service, by any kind's act.

    ``feature_data`` gives the node's reported data for a feature set, or None.
    Each registered kind that defines an act (``DeviceKind.out_of_service``)
    reads it from the sets it names; a device that reports none of them is in
    service.
    """
    return any(kind.out_of_service(feature_data) for kind in device_kinds() if kind.out_of_service is not None)


def is_device_administratively_enabled(*, admin_disabled: bool = False) -> bool:
    """Whether the site is relying on this device — the canonical predicate.

    Args:
        admin_disabled: True when the operator has taken the device out of
            service — the recorded act, the one thing that excludes. A device
            whose kind defines no such act leaves this at its default and is
            always operational.
    """
    return not admin_disabled


def is_node_administratively_enabled(node: object | None) -> bool:
    """Resolve service state straight from a polled node.

    The view-model path is the usual way to reach this, but the alarm queries
    walk device configs rather than view models, and a fleet tally must not
    depend on whether the view-model cache happens to be enabled. This reads
    the same firmware-reported fact the builder does, so both paths agree.

    A node the registry has never seen counts as operational: absence of data
    is not a declaration that a device is out of service, and excluding on it
    would quietly drop devices from tallies for the wrong reason.
    """
    if node is None:
        return True
    get_feature_data = getattr(node, "get_feature_data", None)
    if get_feature_data is None:
        return True
    return is_device_administratively_enabled(admin_disabled=is_out_of_service(get_feature_data))


class _HasAdminEnabledFlag(Protocol):
    """Structural type for anything carrying the resolved flag.

    Read-only, so a frozen view model satisfies it: these rules only read it.
    """

    @property
    def is_administratively_enabled(self) -> bool: ...


VMT = TypeVar("VMT", bound=_HasAdminEnabledFlag)


def all_devices(vms: Iterable[VMT]) -> list[VMT]:
    """Every discovered device, nothing excluded.

    The roster for surfaces that must show the whole site: device rosters and
    lists, the commissioning and fleet-command flows that exist precisely to
    act on parked rows, the distributions that count parked devices
    so an operator can find them, and mesh/diagnostic views that are about
    radios rather than service state.
    """
    return list(vms)


def administratively_enabled_devices(vms: Iterable[VMT]) -> list[VMT]:
    """Only the devices the site is relying on.

    The roster for every tally that answers "how is the site doing?" — fleet
    totals, KPI tiles, fault and alarm counts, a pack's fleet denominators. Pair each
    exclusion with somewhere the excluded rows remain visible; a row that
    vanishes from every surface cannot be brought back into service.
    """
    return [vm for vm in vms if vm.is_administratively_enabled]
