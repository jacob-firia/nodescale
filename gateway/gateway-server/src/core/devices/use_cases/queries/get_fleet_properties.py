# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fleet-scale property read.

Assembled entirely from memory: the in-memory store for node config, the
node registry for what each device last reported, and the sync manager for what
was asked of it. There is no mesh traffic here and no database round-trip, which
is what makes answering for a whole site in one request reasonable at all — the
per-node cost is a dict walk, so a hundred nodes is a hundred dict walks rather
than a hundred polls.

That property is a consequence of ``resolve_device`` being a synchronous
composition over already-held state, not something this module maintains by
being careful. If ``resolve_device`` ever grows an await, this endpoint becomes
a fleet-wide fan-out and the assumption behind it is gone.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Optional

from src.core.devices.records import NodeConfig
from src.core.devices.rules.freshness import compute_quality
from src.core.devices.rules.property_judgment import judge_property, resolve_access
from src.core.devices.schemas.advanced_schemas import PropertyValueInfo
from src.core.devices.schemas.fleet_properties import FleetNodeProperties, FleetPropertiesResponse
from src.core.devices.use_cases.queries.device_resolver import resolve_device
from src.core.shared.clock import epoch, now
from src.mesh import FEATURES

if TYPE_CHECKING:
    from src.core.devices.rules.freshness import Quality
    from src.core.devices.use_cases.queries.device_resolver import ResolvedDevice


def build_property_value_info(
    sync_state: Any,
    reported: Any,
    *,
    feature_set: str,
    prop_name: str,
    is_online: bool,
    quality: Quality,
    poll_interval_sec: float,
    now_epoch: float,
    reported_at: float | None = None,
    access: tuple[bool, bool, bool] | None = None,
) -> PropertyValueInfo:
    """Build one judged property block.

    ``sync_state`` is ``None`` for a property nobody has asked to be anything.
    That is not a lesser answer — the reported value and the access facts are
    still true — so the block is filled in rather than omitted, and only the
    desired-side fields go null.

    ``quality`` is forwarded to the judgment rather than landing on the block:
    it is a fact about the node, and this response carries it once per node
    (``FleetNodeProperties.quality``) instead of repeating it beside every one
    of the two hundred properties a node reports. ``reported_at`` is the one
    per-property age that is not a fact about the node: when the device last
    reported a different value, so a reading frozen at its source shows its
    age on a node whose quality is otherwise good — through the full reads a
    rejoin or a Refresh forces, which re-carry the value without re-stamping it.

    ``access``, ``(is_writable, is_persistent, is_volatile)``, is given for a
    property the compiled data model does not know (a learned set's); otherwise
    it is read from the data model.
    """
    if sync_state is None:
        is_writable, is_persistent, is_volatile = access or resolve_access(feature_set, prop_name)
        return PropertyValueInfo(
            reported=reported,
            reported_at=_as_datetime(reported_at),
            desired=None,
            sync_status=None,
            pending_since=None,
            sent_at=None,
            error_message=None,
            is_writable=is_writable,
            is_persistent=is_persistent,
            is_volatile=is_volatile,
        )

    judgment = judge_property(
        sync_state,
        feature_set=feature_set,
        prop_name=prop_name,
        is_online=is_online,
        quality=quality,
        poll_interval_sec=poll_interval_sec,
        now_epoch=now_epoch,
    )
    return PropertyValueInfo(
        reported=reported,
        reported_at=_as_datetime(reported_at),
        desired=sync_state.desired,
        sync_status=judgment.status,
        stuck=judgment.stuck,
        reason=judgment.reason,
        pending_since=_as_datetime(sync_state.queued_at),
        sent_at=_as_datetime(sync_state.sent_at),
        error_message=sync_state.error_message,
        undo_value=sync_state.undo_value,
        is_writable=judgment.is_writable,
        is_persistent=judgment.is_persistent,
        is_volatile=judgment.is_volatile,
        auto_captured=getattr(sync_state, "auto_captured", False),
    )


def _as_datetime(value: float | None) -> Optional[datetime]:
    return datetime.fromtimestamp(value, tz=UTC) if value is not None else None


def parse_selection(raw: str | None) -> set[str] | None:
    """Parse a comma-separated selection parameter.

    ``None`` (the parameter was not supplied) means "everything" and is
    deliberately distinct from an empty selection, which means "nothing" — a
    caller that computed an empty node list should get an empty answer, not the
    whole site.
    """
    if raw is None:
        return None
    return {item.strip() for item in raw.split(",") if item.strip()}


def _wanted(feature_set: str, prop_name: str, fields: set[str] | None) -> bool:
    """Whether a property is in the field selection.

    A selection entry is either a whole feature set (``pwr``) or one property
    (``pwr.htrMode``). Both spellings are accepted because the two
    questions this endpoint gets asked — "show me everything about power" and
    "show me this one setting across the fleet" — are equally common, and making
    the first spell out every property would put the schema in the caller.
    """
    if fields is None:
        return True
    return feature_set in fields or f"{feature_set}.{prop_name}" in fields


def _build_node(
    resolved: ResolvedDevice,
    config: NodeConfig,
    *,
    fields: set[str] | None,
    poll_interval_sec: float,
    now_epoch: float,
) -> FleetNodeProperties:
    is_online = resolved.connectivity is not None and resolved.connectivity.status == "online"
    # Judged against the caller's ``now_epoch``, the same instant the pending
    # episodes are aged against, so one node's answer describes one moment.
    last_seen = resolved.connectivity.last_seen if resolved.connectivity is not None else None
    quality = compute_quality(
        is_online=is_online,
        seconds_since_last_heard=int(now_epoch - last_seen) if last_seen is not None else None,
    )
    properties: dict[str, dict[str, PropertyValueInfo]] = {}

    for feature_name in resolved.feature_set_names:
        feature_def = FEATURES.get(feature_name)
        if feature_def is None:
            continue
        raw_data = resolved.raw_feature_sets.get(feature_name, {})
        stamps = resolved.reported_at.get(feature_name, {})
        sync_states = resolved.sync_states.get(feature_name, {})

        feature_values: dict[str, PropertyValueInfo] = {}
        for prop in feature_def.properties:
            if not _wanted(feature_name, prop.name, fields):
                continue
            feature_values[prop.name] = build_property_value_info(
                sync_states.get(prop.name),
                raw_data.get(prop.name),
                feature_set=feature_name,
                prop_name=prop.name,
                is_online=is_online,
                quality=quality,
                poll_interval_sec=poll_interval_sec,
                now_epoch=now_epoch,
                reported_at=stamps.get(prop.name),
            )
        if feature_values:
            properties[feature_name] = feature_values

    # "Has this node ever reported?" — not "did it report the fields you asked
    # for". A node filtered down to nothing by the field selection is still a
    # node the gateway has heard from, and calling it unread would be a lie the
    # caller's own query created.
    has_reported = bool(resolved.raw_feature_sets)
    return FleetNodeProperties(
        read_status="ok" if has_reported else "unread",
        online=is_online,
        quality=quality,
        commissioned_at=_as_datetime(config.commissioned_at),
        properties=properties,
    )


def build_fleet_properties(
    store: Any,
    node_registry: Any,
    commands_manager: Any,
    *,
    nodes: set[str] | None = None,
    fields: set[str] | None = None,
    poll_interval_sec: float,
) -> FleetPropertiesResponse:
    """Read properties across a node selection in one pass.

    Args:
        store: In-memory store holding node config.
        node_registry: Live registry of what each device last reported.
        commands_manager: Supplies per-property sync states to the resolver.
        nodes: Node IDs to include; ``None`` means every node.
        fields: Feature sets or ``feature_set.property`` names to include;
            ``None`` means every property.
        poll_interval_sec: Live poll cadence the STUCK threshold scales to.
    """
    now_epoch = epoch()
    selected: list[str]
    unknown: list[str] = []

    if nodes is None:
        selected = [cfg.node_id for cfg in store.get_all(NodeConfig)]
    else:
        known = {cfg.node_id for cfg in store.get_all(NodeConfig)}
        selected = [n for n in sorted(nodes) if n in known]
        unknown = sorted(n for n in nodes if n not in known)

    results: dict[str, FleetNodeProperties] = {}
    for node_id in selected:
        config: NodeConfig | None = store.get(NodeConfig, node_id)
        if config is None:
            # Raced with a delete between the enumeration and here.
            unknown.append(node_id)
            continue
        resolved = resolve_device(
            node_id,
            store,
            node_registry=node_registry,
            commands_manager=commands_manager,
        )
        if resolved is None:
            unknown.append(node_id)
            continue
        results[node_id] = _build_node(
            resolved,
            config,
            fields=fields,
            poll_interval_sec=poll_interval_sec,
            now_epoch=now_epoch,
        )

    return FleetPropertiesResponse(
        nodes=results,
        unknown_nodes=sorted(unknown),
        timestamp=now(),
    )
