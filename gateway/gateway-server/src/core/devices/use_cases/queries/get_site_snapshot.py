# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The whole site in one read, for the console, a dashboard or an agent.

Each part comes from the query that already serves it, never a second
computation: a node's values from ``build_values_response`` (what
``/advanced/values`` serves), each with the label and unit its schema's hints
give and only the fields a reader of a whole site needs, the alarms on its list from ``get_alarms``
(each live one, and each returned to normal that no one has acknowledged yet) with the gateway's
severity rule, and its checklist from ``get_node_checklist`` (what
the commissioning checklist route serves). A reader that compares the snapshot
with those routes finds the same answers.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.core.alarms.use_cases.queries.get_alarms import get_alarms
from src.core.commissioning.use_cases.queries.get_node_checklist import get_node_checklist
from src.core.devices.node_queries import get_all_configs, get_detached_sync_records
from src.core.devices.schemas.site_snapshot import SiteSnapshotResponse, SnapshotAlarm, SnapshotNode, SnapshotValue
from src.core.devices.use_cases.queries.device_resolver import resolve_device
from src.core.devices.use_cases.queries.get_advanced_schema import get_advanced_schema, learned_set_views
from src.core.devices.use_cases.queries.get_advanced_values import build_values_response
from src.core.shared.pagination.page_params import PageParams
from src.mesh import FEATURES

if TYPE_CHECKING:
    from collections.abc import Mapping

    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
    from src.core.alarms.use_cases.schemas.alarm_responses import AlarmDetail
    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.ports import StorePort
    from src.core.devices.schemas.advanced_schemas import AdvancedSchemaResponse, AdvancedValuesResponse
    from src.core.devices.use_cases.property_sync_manager import CommandsManager
    from src.core.devices.use_cases.queries.device_resolver import ResolvedDevice
    from src.core.devices.use_cases.queries.get_advanced_schema import LearnedSetView

__all__ = ["get_site_snapshot"]

# Every active alarm of one node fits: a node has 64 alarm ids.
_ALL_ACTIVE = PageParams(page=1, page_size=1000, sort="timestamp", order="desc")


def _snapshot_alarm(detail: AlarmDetail) -> SnapshotAlarm:
    # The alarm list's own tier, so an agent and the console never disagree: it
    # already holds the tier an app's spec gave a learned bit, which a
    # reclassification from the alarm's type alone would lose.
    return SnapshotAlarm(
        alarm_id=detail.alarm_id,
        type=detail.type,
        message=detail.message,
        severity=detail.severity,
        started_at=detail.timestamp,
        acknowledged=detail.acknowledged,
        returned_to_normal=not detail.active,
    )


def _snapshot_values(
    values: AdvancedValuesResponse, schema: AdvancedSchemaResponse
) -> dict[str, dict[str, SnapshotValue]]:
    """Each property's value and sync state from its values block, its label and unit from its schema hints."""
    out: dict[str, dict[str, SnapshotValue]] = {}
    for set_name, props in values.values.items():
        fs = schema.feature_sets.get(set_name)
        hints = {p.name: p.hints for p in fs.properties} if fs is not None else {}
        block: dict[str, SnapshotValue] = {}
        for name, info in props.items():
            hint = hints.get(name)
            # Built without validation: every field comes from a validated PropertyValueInfo
            # or PropertyHints, and a site holds tens of thousands of these.
            block[name] = SnapshotValue.model_construct(
                value=info.reported,
                label=hint.label if hint is not None else None,
                unit=hint.unit if hint is not None else None,
                desired=info.desired,
                sync_status=info.sync_status,
                stuck=True if info.stuck else None,
            )
        out[set_name] = block
    return out


def _schema_key(
    resolved: ResolvedDevice, learned: Mapping[str, LearnedSetView]
) -> tuple[tuple[str, str | None, str | None], ...]:
    """What a node's schema depends on: its sets, and for a learned set the bundle it came from.

    ``get_advanced_schema`` reads nothing else of the node but its node id, which the
    snapshot takes from the node itself.
    """
    key: list[tuple[str, str | None, str | None]] = []
    for name in resolved.feature_set_names:
        origin = learned[name].origin if name in learned and name not in FEATURES else None
        key.append((name, origin.bundle_sha if origin else None, origin.schema_sha if origin else None))
    return tuple(key)


def get_site_snapshot(
    store: StorePort,
    node_registry: NodeRegistry | None,
    commands_manager: CommandsManager | None,
    alarm_registry: AlarmRegistry,
    *,
    poll_interval_sec: float,
    learned_service: Any = None,
) -> SiteSnapshotResponse:
    """Every commissioned node's values, listed alarms and checklist, under one ``as_of`` time."""
    as_of = datetime.now(UTC)
    nodes: list[SnapshotNode] = []
    # Nodes that report the same sets share one schema, so each is built once per read.
    schemas: dict[tuple[tuple[str, str | None, str | None], ...], AdvancedSchemaResponse] = {}
    for config in sorted(get_all_configs(store), key=lambda c: c.node_id):
        resolved = resolve_device(
            config.node_id, store, node_registry=node_registry, commands_manager=commands_manager
        )
        if resolved is None:
            continue
        learned = learned_set_views(learned_service, resolved)
        values = build_values_response(resolved, poll_interval_sec=poll_interval_sec, learned=learned)
        schema = schemas.get(_schema_key(resolved, learned))
        if schema is None:
            schema = schemas[_schema_key(resolved, learned)] = get_advanced_schema(
                resolved, resolved.node_id, learned
            )
        # The live alarms and the unacknowledged ones: together, every alarm still on the node's
        # list, a returned one included until someone acknowledges (and so archives) it.
        alarms: dict[str, AlarmDetail] = {}
        for status in ("active", "unacknowledged"):
            listed = get_alarms(
                store,
                alarm_registry,
                None,
                params=_ALL_ACTIVE,
                status=status,
                node_id=resolved.node_id,
                node_registry=node_registry,
            )
            alarms.update((detail.id, detail) for detail in listed.items)
        nodes.append(
            SnapshotNode(
                node_id=resolved.node_id,
                name=resolved.name,
                device_id=resolved.device_id,
                online=values.online,
                quality=values.quality,
                values=_snapshot_values(values, schema),
                alarms=[
                    _snapshot_alarm(detail)
                    for detail in sorted(alarms.values(), key=lambda d: d.timestamp, reverse=True)
                ],
                checklist=get_node_checklist(resolved, schema, get_detached_sync_records(store, resolved.node_id)),
            )
        )
    return SiteSnapshotResponse(as_of=as_of, nodes=nodes)
