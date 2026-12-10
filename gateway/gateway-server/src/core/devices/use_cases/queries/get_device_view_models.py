# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Stateless composer — the canonical per-device view models (the union).

Sibling of a pack's flat view-model query, but returns each device's variant of the
discriminated view-model union instead of one kind's flat VM. This is
THE context-rich construction path: every cache-off fallback
(device list, device detail, site aggregate) calls it, so they mirror the
cache-on/recompute output exactly. Context assembly (fleet ``build_base`` +
per-node ``build_for_node``) matches the pack's flat query, so a variant's embedded
sub-model resolves identically.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.core.devices.rules.build_node_view_model import build_node_view_model
from src.core.devices.rules.derive_node_alarm_summary import derive_node_alarm_summary
from src.core.devices.use_cases.services.gateway_context_service import (
    GatewayContextService,
)
from src.core.shared.clock import now as _clock_now

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.devices.node_domain import Node, NodeRegistry
    from src.core.devices.rules.node_view_model_base import NodeViewModelBase


def _last_seen(node: Node) -> datetime | None:
    """Last successful poll as a timezone-aware datetime, or None."""
    ts = getattr(node.connectivity, "last_seen", None)
    return datetime.fromtimestamp(float(ts), tz=UTC) if ts is not None else None


def _resolve_identity(store: Any, device_id: str, configs: dict[str, Any] | None = None) -> tuple[str, str | None]:
    """Resolve ``(node_id, name)`` for a device MAC from the store config.

    The store's ``NodeConfig`` is the authoritative identity source: the
    cache keys its node VMs by the same ``node_id`` (its ``effective_wid``)
    and a pack's flat view-model query reads ``config.node_id`` too — so
    resolving here guarantees the cache-off list keys devices identically to the
    cache-on list. The ``NodeIndex`` is deliberately NOT consulted: its
    route-injected instance is not guaranteed populated at request time, which
    would silently key the fallback list by raw MAC. Falls back to the MAC when a
    polling node has no config yet, matching the cache's ``inputs.node_id ?? mac``.

    ``configs`` is the store's configs indexed by MAC, for a caller resolving
    the whole fleet; without it, each call scans every config.
    """
    if store is None:
        return device_id, None
    if configs is not None:
        config = configs.get(device_id)
    else:
        from src.core.devices.node_queries import get_config_by_device_id

        config = get_config_by_device_id(store, device_id)
    if config is None:
        return device_id, None
    return (getattr(config, "node_id", None) or device_id), getattr(config, "name", None)


def _build_one(
    svc: GatewayContextService,
    node: Node,
    *,
    node_id: str,
    name: str | None,
    fleet_ctx: Any,
    now: datetime,
    alarm_registry: Any = None,
    served_kinds: frozenset[str] | None = None,
    setup_incomplete: bool = False,
    is_detached: bool = False,
) -> NodeViewModelBase:
    """Assemble one union VM with the per-device context layered on the fleet base.

    The same per-device context feeds the optimistic overlay inside a pack's
    builder AND the state-chain resolver (one ``sync_states`` dict), so a
    variant's embedded sub-model is byte-identical to the cache-on build for the same
    device and context.

    The alarm rollup (count + unacked + alarm-aware status) is derived here from
    ``alarm_registry`` and threaded into the builder, mirroring the cache path
    (view_model_cache_handler) so this cache-off build matches cache-on.
    """
    per_device_ctx = svc.build_for_node(node, last_seen=_last_seen(node), base=fleet_ctx)
    active_alarm_count, has_unacknowledged, node_status = derive_node_alarm_summary(
        alarm_registry=alarm_registry,
        node_id=node_id,
        is_online=node.is_online,
        feature_data=node.get_feature_data,
        setup_incomplete=setup_incomplete,
    )
    return build_node_view_model(
        node=node,
        now=now,
        node_id=node_id,
        name=name,
        sync_states=per_device_ctx.get("sync_states") if per_device_ctx else None,
        fleet_ctx=per_device_ctx,
        active_alarm_count=active_alarm_count,
        has_unacknowledged=has_unacknowledged,
        node_status=node_status,
        is_detached=is_detached,
        served_kinds=served_kinds,
    )


def get_device_view_models(
    *,
    node_registry: NodeRegistry,
    store: Any,
    gateway_context_service: GatewayContextService | None = None,
    now: datetime | None = None,
    alarm_registry: Any = None,
    served_kinds: frozenset[str] | None = None,
    setup_incomplete_fn: Callable[[str], bool] | None = None,
) -> list[NodeViewModelBase]:
    """Build the canonical union VM for every discovered node, context-rich.

    Sorted by VM id for stable rendering — matches the cache's read order.
    ``gateway_context_service`` is the app's composed context service (the
    one the cache rebuilds with); without one, the context carries only the
    core's per-device fields. ``setup_incomplete_fn`` is given only for a product that turns on the setup
    status option, as on the cache's rebuild.
    """
    svc = gateway_context_service or GatewayContextService()
    fleet_ctx = svc.build_base()
    ts_now = now or _clock_now()

    configs = None
    if store is not None:
        from src.core.devices.node_queries import configs_by_device_id

        configs = configs_by_device_id(store)

    vms: list[NodeViewModelBase] = []
    for node in node_registry.all():
        wid, name = _resolve_identity(store, node.device_id, configs)
        config = configs.get(node.device_id) if configs is not None else None
        vms.append(
            _build_one(
                svc,
                node,
                node_id=wid,
                name=name,
                fleet_ctx=fleet_ctx,
                now=ts_now,
                alarm_registry=alarm_registry,
                served_kinds=served_kinds,
                setup_incomplete=bool(setup_incomplete_fn and setup_incomplete_fn(wid)),
                is_detached=bool(getattr(config, "is_detached", False)),
            )
        )
    vms.sort(key=lambda vm: vm.id)
    return vms


def get_device_view_model(
    device_id: str,
    *,
    node: Node,
    node_id: str,
    name: str | None = None,
    gateway_context_service: GatewayContextService | None = None,
    now: datetime | None = None,
    alarm_registry: Any = None,
    served_kinds: frozenset[str] | None = None,
    setup_incomplete_fn: Callable[[str], bool] | None = None,
    is_detached: bool = False,
) -> NodeViewModelBase:
    """Build the canonical union VM for a single node, context-rich.

    ``is_detached`` is the stored config's flag, which the caller has in hand.
    """
    del device_id  # accepted for call-site symmetry; node + node_id are authoritative
    svc = gateway_context_service or GatewayContextService()
    fleet_ctx = svc.build_base()
    return _build_one(
        svc,
        node,
        node_id=node_id,
        name=name,
        fleet_ctx=fleet_ctx,
        now=now or _clock_now(),
        alarm_registry=alarm_registry,
        served_kinds=served_kinds,
        setup_incomplete=bool(setup_incomplete_fn and setup_incomplete_fn(node_id)),
        is_detached=is_detached,
    )
