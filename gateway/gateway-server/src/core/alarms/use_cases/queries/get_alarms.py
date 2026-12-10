# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Get paginated alarm list with filtering and sorting."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, NamedTuple, Optional

from src.core.alarms.boards import threshold_readings
from src.core.alarms.use_cases.alarm_domain import SITE_NODE_ID, merged_alarm_records
from src.core.alarms.use_cases.queries.alarm_scope import is_config_in_alarm_scope, site_alarm_manager
from src.core.alarms.use_cases.queries.build_alarm_detail import build_alarm_detail
from src.core.devices.enums import AlarmType
from src.core.devices.node_queries import get_all_configs
from src.core.devices.rules.device_classification import role_matches, roles_from_features
from src.core.devices.rules.device_type_helpers import derive_device_type
from src.core.devices.rules.natural_sort import natural_sort_key
from src.core.shared.schemas.pagination import PaginatedList
from src.core.shared.search import matches_address_search

if TYPE_CHECKING:
    from collections.abc import Mapping

    from src.core.alarms.use_cases.alarm_manager import AlarmConfigCache, AlarmManager, AlarmRegistry
    from src.core.alarms.use_cases.schemas.alarm_responses import AlarmDetail
    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.ports import StorePort
    from src.core.shared.pagination import PageParams


def status_filter_matches(status: str | None, *, is_rtn: bool, is_ack: bool) -> bool:
    """Does this alarm belong under the named status filter?

    One predicate per name, on two independent axes. `active` and `rtn` split
    on liveness -- has the condition ended? `acknowledged` and `unacknowledged`
    split on whether anyone has looked at it. The axes are orthogonal, so the
    four filters overlap: a live alarm someone acknowledged satisfies `active`
    and `acknowledged` both. That is the design, not a leak.

    Acknowledgement deliberately has no say in `active`. Acking records that an
    operator has seen a condition, not that it ended -- ISA-18.2 keeps ACT
    UNACK and ACT ACK as two live states for exactly this reason. Folding it in
    made the default view a subset of the badge's count, so acking a live alarm
    dropped it from the page the badge links to while the badge still counted
    it.

    `active` currently selects the same alarms as the annunciation rule
    (`is_annunciated`), because both reduce to "has not returned to normal".
    They are kept as separate expressions on purpose: when firmware carries
    severity, a high-severity recovered alarm is expected to annunciate again
    while remaining, in plain fact, not active.

    An unrecognised name (including None, and "all") constrains nothing.
    """
    if status == "active":
        return not is_rtn
    if status == "rtn":
        return is_rtn
    if status == "acknowledged":
        return is_ack
    if status == "unacknowledged":
        return not is_ack
    return True


class _Device(NamedTuple):
    """What every alarm row of one device shares, gathered once per device."""

    node_id: str
    name: str
    mac_address: str
    temperatures: list[float] | None
    threshold_cache: Any
    role: str | None


_Row = tuple[_Device, dict[str, Any], bool, bool, bool, str]
"""One alarm, unbuilt: its device, its stored record, whether that record is
archived, returned-to-normal, acknowledged, and its type value."""

_ALARM_TYPE_VALUES = frozenset(t.value for t in AlarmType)


def _type_value(raw: Any) -> str:
    """The value ``AlarmDetail.type`` will carry for a stored ``alarm_type``.

    The set lookup is the fast path for the stored string. Anything else goes
    through the enum, which normalises a member and raises on an unknown name
    exactly as building the detail row would.
    """
    if type(raw) is str and raw in _ALARM_TYPE_VALUES:
        return raw
    return AlarmType(raw).value


def _matches_search(search: str, device: _Device, record: dict[str, Any]) -> bool:
    """The search over the fields ``AlarmDetail`` shows: message, name, id and MAC."""
    message = record.get("message", f"Alarm {record.get('alarm_id', 0)}")
    return matches_address_search(
        search, message, device.name or device.node_id, device.node_id, device.mac_address
    )


def _severity(row: _Row) -> int:
    """``compute_severity_key`` from the row's flags rather than a built detail."""
    is_rtn, is_ack = row[3], row[4]
    if not is_rtn:
        return 2 if is_ack else 3
    return 1


def _sort_rows(rows: list[_Row], sort: str, *, reverse: bool) -> None:
    """Order *rows* exactly as sorting their built ``AlarmDetail`` rows would.

    Each key is the value the detail row would carry: ``timestamp`` is
    ``started_at``, ``type`` the type value, ``nodeName`` the display name
    (the id when unnamed), ``severity`` the liveness/acknowledgement rank. The
    sort is stable and the rows arrive in the detail rows' order, so ties land
    in the same order too. An unknown sort leaves history order.

    One divergence, for a record with no ``started_at`` (``AlarmState`` always
    sets one): it sorts as the request time, where the detail row's own
    fallback took the time of each build.
    """
    if sort == "timestamp":
        request_time = datetime.now(UTC)
        rows.sort(key=lambda r: r[1].get("started_at") or request_time, reverse=reverse)
    elif sort == "type":
        rows.sort(key=lambda r: r[5], reverse=reverse)
    elif sort == "nodeName":
        name_keys: dict[str, list[str | int]] = {}

        def name_key(row: _Row) -> list[str | int]:
            device = row[0]
            key = name_keys.get(device.node_id)
            if key is None:
                key = name_keys[device.node_id] = natural_sort_key(device.name or device.node_id)
            return key

        rows.sort(key=name_key, reverse=reverse)
    elif sort == "severity":
        rows.sort(key=_severity, reverse=reverse)


def _build(row: _Row) -> AlarmDetail:
    device, record, archived = row[0], row[1], row[2]
    return build_alarm_detail(
        node_id=device.node_id,
        node_name=device.name,
        # The merged history marks an archived record returned to normal on a
        # copy; this is the one place a full record is needed, so copy here.
        alarm_dict={**record, "returned_to_normal": True} if archived else record,
        temperatures=device.temperatures,
        threshold_cache=device.threshold_cache,
        mac_address=device.mac_address,
        device_type=device.role,
    )


def _devices_in_scope(
    store: StorePort | None,
    alarm_registry: AlarmRegistry,
    node_registry: NodeRegistry | None,
    *,
    node_id: Optional[str],
    kind_filters: Mapping[str, bool],
    role: Optional[str],
) -> list[tuple[_Device, AlarmManager]]:
    """Every device the hidden filters (one device, fleet scope, role) admit, with its alarm manager."""
    devices: list[tuple[_Device, AlarmManager]] = []
    for cfg in get_all_configs(store) if store else []:
        if node_id and cfg.node_id != node_id:
            continue

        # Fleet scope only -- a device's own alarm list is its own record and
        # shows everything. See alarm_scope for the rule.
        if not node_id and not is_config_in_alarm_scope(cfg, node_registry):
            continue

        if node_registry is not None:
            node = node_registry.get(cfg.device_id)
            feature_sets = node.get_all_feature_data() if node else {}
        else:
            feature_sets = {}
        # Single in-memory source of truth: the open role map derived from the
        # feature-set names this device has reported. Every role it carries is
        # present, so `role=<r>` and `role=!<r>` partition the fleet.
        device_roles = roles_from_features(feature_sets.keys())
        if role is not None and not role_matches(role, device_roles):
            continue

        # What the device *is*, carried onto each AlarmDetail so a pushed alarm
        # can be filed into a device-filtered list without a refetch. A separate
        # question from the filter above: that asks which roles the device
        # carries, this picks the one kind the hierarchy resolves it to.
        device_type = derive_device_type(feature_sets.keys())

        # The kind filters ask the other question: not "does it carry this
        # capability" but "is this the one kind it classifies as". They
        # partition the fleet, so selecting one kind excludes the others
        # cleanly, and a device carrying a role that extends a kind's answers
        # as that kind while also carrying its own role.
        if any((device_type == kind) != wanted for kind, wanted in kind_filters.items()):
            continue

        mgr = alarm_registry.get(cfg.node_id)
        if not mgr:
            continue

        device = _Device(
            node_id=cfg.node_id,
            name=cfg.name,
            mac_address=cfg.device_id,
            temperatures=threshold_readings(feature_sets.get),
            threshold_cache=mgr.config_cache,
            role=device_type,
        )
        devices.append((device, mgr))

    site = site_alarm_manager(
        alarm_registry,
        node_id=node_id,
        device_filtered=role is not None or bool(kind_filters),
    )
    if site is not None:
        device = _Device(
            node_id=SITE_NODE_ID,
            name=SITE_NODE_ID,
            mac_address="",
            temperatures=None,
            threshold_cache=site.config_cache,
            role=None,
        )
        devices.append((device, site))
    return devices


def get_alarms(
    store: StorePort | None,
    alarm_registry: AlarmRegistry,
    config_cache: AlarmConfigCache | None,  # noqa: ARG001
    *,
    params: PageParams,
    status: Optional[str] = None,
    node_id: Optional[str] = None,
    kind_filters: Mapping[str, bool] | None = None,
    role: Optional[str] = None,
    alarm_type: Optional[str] = None,
    search: Optional[str] = None,
    node_registry: NodeRegistry | None = None,
) -> PaginatedList[AlarmDetail]:
    """Get paginated alarm list with filtering and sorting.

    Builds an ``AlarmDetail`` only for the rows of the returned page. History
    is a 200-entry ring per device, so a large site holds over a hundred
    thousand entries, and the alarm table polls with no status filter. A
    detail row costs tens of microseconds to build; building one per entry
    before slicing out a page made every poll cost the whole history. So the
    filters, the counts and the sort all run over the stored records, using
    the values the detail row would carry, and only the page is built.

    No memo on top: alarms change several times a minute on a real site, so a
    memo keyed on alarm transitions would rarely hit.
    """
    devices = _devices_in_scope(
        store,
        alarm_registry,
        node_registry,
        node_id=node_id,
        kind_filters=kind_filters or {},
        role=role,
    )

    # Cross-filtered counts, one per filter predicate, taken in the same pass
    # as the status, type and search filters.
    #
    # These are not four buckets over one partition. `active`/`rtn` partition
    # the alarms by liveness and `acknowledged`/`unacknowledged` partition the
    # same alarms by whether anyone has looked at them, so each pair sums to
    # the total and the four together do not. See `status_filter_matches`.
    status_counts: dict[str, int] = {"active": 0, "acknowledged": 0, "rtn": 0, "unacknowledged": 0}
    effective_status = status if status != "all" else None
    admitted = {
        (is_rtn, is_ack): status_filter_matches(effective_status, is_rtn=is_rtn, is_ack=is_ack)
        for is_rtn in (False, True)
        for is_ack in (False, True)
    }
    matched: list[_Row] = []
    type_counts: dict[str, int] = {}

    for device, mgr in devices:
        for record, archived in merged_alarm_records(mgr):
            is_rtn = archived or bool(record.get("returned_to_normal", False))
            is_ack = bool(record.get("acknowledged", False))
            status_counts["rtn" if is_rtn else "active"] += 1
            status_counts["acknowledged" if is_ack else "unacknowledged"] += 1

            if not admitted[is_rtn, is_ack]:
                continue
            type_value = _type_value(record.get("alarm_type", "high_temperature"))
            if alarm_type and type_value != alarm_type:
                continue
            if search and not _matches_search(search, device, record):
                continue

            matched.append((device, record, archived, is_rtn, is_ack, type_value))
            type_counts[type_value] = type_counts.get(type_value, 0) + 1

    _sort_rows(matched, params.sort or "timestamp", reverse=(params.order == "desc"))

    return PaginatedList.from_offset(
        items=[_build(row) for row in matched[params.offset : params.offset + params.limit]],
        total_count=len(matched),
        offset=params.offset,
        limit=params.limit,
        filter_counts={"status": status_counts, "type": type_counts},
    )
