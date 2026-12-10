# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""List devices use case — filter, sort, facet, paginate NodeSummaryFlat.

Pure function: reads from StorePort via repos, builds device summaries, applies
filtering/sorting/faceting/pagination. Alarm counts are injected via
get_alarm_counts_fn to keep this tier independent of the AlarmRecord store.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, NamedTuple, Optional

from src.core.devices.node_queries import get_all_configs, get_commissioned, get_position_nv_view
from src.core.devices.rules.device_classification import flagged_kinds, role_matches
from src.core.devices.rules.natural_sort import natural_sort_key
from src.core.devices.rules.summarize_sync import SyncSummary, summarize_sync_states
from src.core.devices.use_cases.queries.build_device_summary import build_device_summary
from src.core.shared.search import matches_address_search

if TYPE_CHECKING:
    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.ports import StorePort
    from src.core.devices.schemas.node import NodeSummaryFlat
    from src.core.devices.use_cases.property_sync_manager import CommandsManager


class AlarmCounts(NamedTuple):
    """One node's alarms, as the alarm registry counts them.

    The three buckets feed the status chain. ``annunciated`` is the alarm
    domain's own answer to "how many are live" and is the only number a summary
    may show as its alarm count: summing buckets here is how the list once
    counted recovered alarms that the device's own page did not.
    """

    active_unacknowledged: int
    active_acknowledged: int
    rtn: int
    annunciated: int


#: Signature: (node_id) -> that node's AlarmCounts.
AlarmCountsFn = Callable[[str], AlarmCounts]

_SORT_FIELDS = {
    "name",
    "primaryTemp",
    "lastSeen",
    "nodeStatus",
    "batteryLevel",
    "signalStrength",
    "uptime",
    "activeAlarmCount",
    "tempSensorCount",
    "online",
}
_ORDER_VALUES = {"asc", "desc"}


def _flagged_kind_for(short_name: str) -> str | None:
    """The kind the UI's single-select "Type" filter names by its short name.

    A device's kind is exclusive (see ``build_device_summary``), so one
    selection is one kind, which the flagged kinds' booleans cannot express on
    their own, because a single select can only write one query parameter.
    """
    for kind in flagged_kinds():
        if kind.flag is not None and kind.flag.short_name == short_name:
            return kind.kind
    return None


@dataclass(frozen=True)
class ListDevicesQuery:
    """Parameters for the list_devices use case."""

    offset: int = 0
    limit: int = 50
    sort: str = "name"
    order: str = "asc"
    # Faceted filters (disjunctive — counts computed across the full set)
    online: Optional[bool] = None
    node_status: Optional[str] = None
    # Each flagged kind's boolean filter the request set: the kind, and whether
    # the device must classify as it.
    kind_filters: Mapping[str, bool] = field(default_factory=dict)
    # The generic role filter, additive to the kind filters above rather than a
    # replacement for them. It names a canonical role (shared/features_desc.py:ROLES),
    # so any role is filterable, including one no kind names, which no kind
    # filter could reach. It also answers a different question — a role is a
    # capability a device may hold alongside others, while a kind filter reports
    # the single kind the device classified as. Both are on the wire; a caller
    # picks the one that matches its question.
    role: Optional[str] = None
    # The single-select kind filter: one flagged kind's short name.
    device_type: Optional[str] = None
    # Non-faceted filters (applied before facet snapshot)
    commissioned: Optional[bool] = None  # None = include all
    search: Optional[str] = None  # substring match on name or device_id


@dataclass
class ListDevicesResult:
    """Result from the list_devices use case."""

    items: list[NodeSummaryFlat]
    total_count: int
    offset: int
    limit: int
    # Cross-filtered facet counts: {field: {str(value): count}}
    filter_counts: dict[str, dict[str, int]] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def list_devices(
    store: StorePort,
    query: ListDevicesQuery,
    *,
    get_alarm_counts_fn: AlarmCountsFn,
    node_registry: NodeRegistry,
    commands_manager: CommandsManager | None = None,
    summaries_fn: Callable[[], list[NodeSummaryFlat]] | None = None,
    setup_incomplete_fn: Callable[[str], bool] | None = None,
) -> ListDevicesResult:
    """Read StorePort + NodeRegistry → build summaries → filter/sort/facet/paginate.

    Args:
        store: In-memory StorePort (must have NodeConfig registered).
        query: Filter/sort/pagination parameters.
        get_alarm_counts_fn: Callable(node_id) returning its AlarmCounts.
        node_registry: NodeRegistry for device connectivity and feature data.
        summaries_fn: Supplies the fleet's summaries instead of building them
            here. The maintained read model passes its own accessor; omitting
            it keeps the from-scratch build, which is what every caller without
            a read model wants and what the parity test measures against.
        commands_manager: Source of live per-property sync state, used for each
            row's sync summary. Read live rather than from the durable table
            because that table is only refreshed by a *successful* poll — a
            device that just went dark, which is exactly when an operator wants
            to know a write did not land, would otherwise show its last
            pre-outage status. Omitting it leaves every row's summary None.
        setup_incomplete_fn: ``(node_id) -> bool`` for a product that turns
            on the setup status option, for the from-scratch build; the read
            model asks its own. None derives every status as before.

    Returns:
        ListDevicesResult with items, total_count, and cross-filtered facet counts.
    """
    # 1. Every device's summary.
    #
    # A caller that maintains them supplies them; otherwise they are built here,
    # which costs one summary per device in the fleet on every request. The two
    # produce the same list — a parity test compares them directly — so
    # everything below is unchanged either way.
    summaries = (
        summaries_fn()
        if summaries_fn is not None
        else _build_all_summaries(store, get_alarm_counts_fn, node_registry, commands_manager, setup_incomplete_fn)
    )

    # 2. Apply non-faceted filters first (commissioned, search)
    summaries = _apply_nonfaceted_filters(summaries, query)

    # 3. Snapshot all summaries at this point for cross-filter facet counting
    facet_snapshot = summaries[:]

    # 4. Apply faceted filters (online, node_status, role)
    summaries = _apply_faceted_filters(summaries, query)

    # 5. Sort
    summaries = _sort(summaries, query.sort, query.order)

    # 6. Total count after all filters (before pagination)
    total_count = len(summaries)

    # 7. Cross-filtered facet counts (each facet counted over all-other-facets applied)
    filter_counts = _compute_cross_filtered_counts(facet_snapshot, query)

    # 8. Paginate
    start = query.offset
    end = query.offset + query.limit
    page = summaries[start:end]

    return ListDevicesResult(
        items=page,
        total_count=total_count,
        offset=query.offset,
        limit=query.limit,
        filter_counts=filter_counts,
    )


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _build_all_summaries(
    store: StorePort,
    get_alarm_counts_fn: AlarmCountsFn,
    node_registry: NodeRegistry,
    commands_manager: CommandsManager | None = None,
    setup_incomplete_fn: Callable[[str], bool] | None = None,
) -> list[NodeSummaryFlat]:
    """Build NodeSummaryFlat for every NodeConfig in StorePort."""
    configs = get_all_configs(store)
    summaries: list[NodeSummaryFlat] = []
    for config in configs:
        node = node_registry.get(config.device_id)
        feature_sets = node.get_all_feature_data() if node else {}
        counts = get_alarm_counts_fn(config.node_id)
        summary = build_device_summary(
            config,
            node,
            feature_sets,
            active_unacknowledged=counts.active_unacknowledged,
            active_acknowledged=counts.active_acknowledged,
            rtn_count=counts.rtn,
            annunciated=counts.annunciated,
            position_nv=get_position_nv_view(store, config.node_id),
            sync_summary=_sync_summary_for(commands_manager, config.device_id),
            commissioned=get_commissioned(store, config.node_id),
            setup_incomplete=setup_incomplete_fn(config.node_id) if setup_incomplete_fn else False,
        )
        summaries.append(summary)
    return summaries


def _sync_summary_for(commands_manager: CommandsManager | None, device_id: str) -> SyncSummary | None:
    """The device's most salient unconverged status, or None.

    A device with no sync manager has never had a write tracked against it in
    this process, which is nothing to report rather than something unknown.
    """
    if commands_manager is None:
        return None
    manager = commands_manager.get_existing_sync_manager(device_id)
    if manager is None:
        return None
    return summarize_sync_states(manager.get_all_property_sync_states())


def _apply_nonfaceted_filters(
    summaries: list[NodeSummaryFlat],
    query: ListDevicesQuery,
) -> list[NodeSummaryFlat]:
    """Apply filters that are NOT part of disjunctive faceting."""
    result = summaries

    if query.commissioned is not None:
        # `is commissioned` is the device's answer, and a device on
        # firmware without the flag answers None — which is neither True nor
        # False and therefore matches neither side of this filter. It belongs
        # in the wizard's "needs attention" list, not silently in whichever
        # bucket a coercion would drop it into.
        result = [s for s in result if s.is_commissioned is query.commissioned]

    if query.search:
        result = [s for s in result if matches_address_search(query.search, s.name, s.id, s.mac_address)]

    return result


def _apply_faceted_filters(
    summaries: list[NodeSummaryFlat],
    query: ListDevicesQuery,
) -> list[NodeSummaryFlat]:
    """Apply faceted filters (online, node_status, capability booleans)."""
    result = summaries

    if query.online is not None:
        result = [s for s in result if s.online == query.online]

    if query.node_status is not None:
        result = [s for s in result if s.node_status == query.node_status]

    for kind, wanted in query.kind_filters.items():
        result = [s for s in result if (s.kind == kind) == wanted]

    if query.role is not None:
        result = [s for s in result if role_matches(query.role, s.roles)]

    selected = _flagged_kind_for(query.device_type) if query.device_type else None
    if selected:
        result = [s for s in result if s.kind == selected]

    return result


# Numeric list columns, keyed by the sort field the web table sends (the
# column's accessor key). Each reads the value its cell displays: battery
# sorts by battery_soc, which is already voltage-corrected, so the order
# matches the percentage the operator reads rather than the raw pack voltage.
_NUMERIC_SORT_FIELDS: dict[str, Callable[[NodeSummaryFlat], Optional[float]]] = {
    "batteryLevel": lambda s: s.battery_soc,
    "signalStrength": lambda s: s.signal_strength,
    "uptime": lambda s: s.uptime,
    "activeAlarmCount": lambda s: s.active_alarm_count,
    "tempSensorCount": lambda s: s.temp_sensor_count,
    # Online first when descending; offline devices sort together ascending.
    "online": lambda s: float(s.online),
}


def _sort_numeric(
    summaries: list[NodeSummaryFlat],
    value: Callable[[NodeSummaryFlat], Optional[float]],
    *,
    reverse: bool,
) -> list[NodeSummaryFlat]:
    """Sort by a numeric value, devices with no reading last in both directions.

    Rows are name-ordered first so equal values keep a stable order from page
    to page — a device must not drift between pages while the operator walks
    them looking for it.
    """
    by_name = sorted(summaries, key=lambda s: natural_sort_key(s.name))
    present = [(v, s) for s in by_name if (v := value(s)) is not None]
    missing = [s for s in by_name if value(s) is None]
    present.sort(key=lambda pair: pair[0], reverse=reverse)
    return [s for _, s in present] + missing


def _sort(
    summaries: list[NodeSummaryFlat],
    sort: str,
    order: str,
) -> list[NodeSummaryFlat]:
    """Sort the summary list."""
    reverse = order == "desc"

    numeric_value = _NUMERIC_SORT_FIELDS.get(sort)
    if numeric_value is not None:
        return _sort_numeric(summaries, numeric_value, reverse=reverse)
    if sort == "name":
        return sorted(summaries, key=lambda s: natural_sort_key(s.name), reverse=reverse)
    if sort == "primaryTemp":
        # None values sorted last regardless of direction
        return sorted(
            summaries,
            key=lambda s: (s.primary_temp is None, s.primary_temp or 0.0),
            reverse=reverse,
        )
    if sort == "lastSeen":
        return sorted(
            summaries,
            key=lambda s: (s.last_seen is None, s.last_seen),
            reverse=reverse,
        )
    if sort == "nodeStatus":
        return sorted(
            summaries,
            key=lambda s: str(s.node_status),
            reverse=reverse,
        )
    # Unknown sort field: fall back to name
    return sorted(summaries, key=lambda s: natural_sort_key(s.name), reverse=reverse)


def _compute_cross_filtered_counts(
    snapshot: list[NodeSummaryFlat],
    query: ListDevicesQuery,
) -> dict[str, dict[str, int]]:
    """Compute cross-filtered facet counts using disjunctive faceting.

    For each facet dimension, count values using all OTHER active facet filters
    applied (but not the filter for that dimension itself). This lets the UI show
    how many results each option would yield if the user selects it.

    Returns a dict of {facet_name: {str(value): count}}.
    """
    counts: dict[str, dict[str, int]] = {}

    # --- online facet ---
    # Apply all facets EXCEPT online
    pool = _apply_except(snapshot, query, exclude="online")
    counts["online"] = _count_bool(pool, "online")

    # --- nodeStatus facet ---
    pool = _apply_except(snapshot, query, exclude="node_status")
    counts["nodeStatus"] = _count_str(pool, "node_status")

    # --- kind-boolean facets, one per flagged kind, keyed by its query parameter ---
    flags = [(kind.kind, kind.flag) for kind in flagged_kinds() if kind.flag is not None]
    for kind, flag in flags:
        pool = _apply_except(snapshot, query, exclude=kind)
        counts[flag.alias] = _count_kind(pool, kind)

    # --- role facet ---
    # One open facet for the whole role dimension, keyed by canonical role name,
    # mirroring the single `role` parameter that filters it. It is additive to the
    # kind facets above, not a replacement: those cover only the flagged kinds,
    # so they cannot carry a role no kind names, and they count the single kind
    # a device classified as rather than every capability it holds. The two
    # therefore do not sum to the same total, and a caller that treats them as
    # one dimension will double-count every hybrid device.
    pool = _apply_except(snapshot, query, exclude="role")
    counts["role"] = _count_roles(pool)

    # --- deviceType facet ---
    # Keyed by the UI's own option values so the Type select can show "how many
    # would I get" without the frontend having to translate anything.
    if flags:
        pool = _apply_except(snapshot, query, exclude="device_type")
        counts["deviceType"] = {flag.short_name: sum(1 for s in pool if s.kind == kind) for kind, flag in flags}

    return counts


def _apply_except(
    summaries: list[NodeSummaryFlat],
    query: ListDevicesQuery,
    exclude: str,
) -> list[NodeSummaryFlat]:
    """Apply all faceted filters from query except the named dimension (a kind's name for its filter)."""
    result = summaries

    if exclude != "online" and query.online is not None:
        result = [s for s in result if s.online == query.online]

    if exclude != "node_status" and query.node_status is not None:
        result = [s for s in result if s.node_status == query.node_status]

    for kind, wanted in query.kind_filters.items():
        if exclude != kind:
            result = [s for s in result if (s.kind == kind) == wanted]

    if exclude != "role" and query.role is not None:
        result = [s for s in result if role_matches(query.role, s.roles)]

    if exclude != "device_type" and query.device_type:
        selected = _flagged_kind_for(query.device_type)
        if selected:
            result = [s for s in result if s.kind == selected]

    return result


def _count_kind(summaries: list[NodeSummaryFlat], kind: str) -> dict[str, int]:
    """Count the devices that classify as this kind ("True") and those that do not ("False")."""
    counter: Counter[str] = Counter()
    for s in summaries:
        counter[str(s.kind == kind)] += 1
    return dict(counter)


def _count_bool(
    summaries: list[NodeSummaryFlat],
    attr: str,
) -> dict[str, int]:
    """Count True/False occurrences of a boolean attribute."""
    counter: Counter[str] = Counter()
    for s in summaries:
        counter[str(getattr(s, attr))] += 1
    return dict(counter)


def _count_roles(summaries: list[NodeSummaryFlat]) -> dict[str, int]:
    """Count how many summaries carry each canonical role.

    Keyed by role name and counting positives only, unlike the
    ``{"True": n, "False": m}`` shape the other facets use. A facet answers
    "how many results would picking this option give me", and here the
    pickable options are role names; `!role` negation is a form of the filter
    rather than an option of its own, so it needs no bucket.

    Every role named by any summary's map gets an entry even at zero, so a role
    the current fleet happens not to carry still appears as a selectable option
    instead of vanishing from the filter UI.
    """
    counter: Counter[str] = Counter()
    for s in summaries:
        for name, held in s.roles.items():
            counter[name] += int(bool(held))
    return dict(counter)


def _count_str(
    summaries: list[NodeSummaryFlat],
    attr: str,
) -> dict[str, int]:
    """Count occurrences of a string attribute."""
    counter: Counter[str] = Counter()
    for s in summaries:
        val = getattr(s, attr)
        counter[str(val)] += 1
    return dict(counter)
