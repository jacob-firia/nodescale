# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Post-ingest handler: recompute the polled device's view model.

Wires the `ViewModelCache` into the existing ingest handler chain.
Runs after the canonical ingest is complete so cached VMs reflect the
freshest node data when API routes serve requests -- the next
``GET /api/v1/devices/view-models`` reads what this handler stored.

Gated by `view_model_cache_enabled`. When `false`, this handler is a
no-op and API routes fall back to inline VM assembly.

Exceptions raised inside the cache or builders are caught and logged;
they MUST NOT break the rest of the ingest pipeline.

The same per-device rebuild also runs after an alarm transition
(``make_alarm_transition_rebuilder``): the VM carries the alarm count, and the
poll that rebuilds it runs before the alarms it raises.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.core.devices.aggregate.view_model_cache import ViewModelCache
    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.poll_result import PollResult
    from src.core.devices.ports import StorePort
    from src.core.devices.use_cases.services.gateway_context_service import (
        GatewayContextService,
    )
    from src.core.gateway.use_cases.services.gateway_settings_service import (
        GatewaySettingsService,
    )

log = logging.getLogger(__name__)


Rebuild = Callable[["StorePort", str], None]


def _make_rebuild(
    *,
    cache: ViewModelCache,
    node_registry: NodeRegistry,
    context_service: GatewayContextService,
    settings_service: GatewaySettingsService,
    alarm_registry: Any = None,
    commands_manager: Any = None,
    setup_incomplete_fn: Callable[[str], bool] | None = None,
) -> Rebuild:
    """Rebuild one device's cached VM from everything known of it now.

    ``setup_incomplete_fn`` is given only for a product that turns on the setup
    status option: it says whether a node's commissioning checklist is
    incomplete, and the VM's status then reads ``pending`` below every alarm.
    """

    def rebuild(store: StorePort, device_id: str) -> None:
        from src.core.devices.aggregate.vm_build_inputs import VMBuildInputs
        from src.core.devices.node_queries import get_config_by_device_id
        from src.core.devices.rules.derive_node_alarm_summary import (
            derive_node_alarm_summary,
        )

        try:
            if not settings_service.get_view_model_cache_enabled():
                return
            node = node_registry.get(device_id)
            if node is None:
                return
            ctx = context_service.build_for_node(node)
            wp_config = get_config_by_device_id(store, device_id)
            name: str | None = wp_config.name if wp_config is not None else None
            node_id: str | None = wp_config.node_id if wp_config is not None else None
            active_alarm_count, has_unacknowledged, node_status = derive_node_alarm_summary(
                alarm_registry=alarm_registry,
                node_id=node_id,
                is_online=node.is_online,
                feature_data=node.get_feature_data,
                setup_incomplete=bool(setup_incomplete_fn and node_id and setup_incomplete_fn(node_id)),
            )
            # Per-device sync state, for drift-alarm rendering and for the
            # in-service decision. ``get_or_create`` rather than
            # ``get_existing_sync_manager``: the latter never constructs, so on
            # the first poll after a restart no manager exists yet and the
            # persisted desired values -- including an operator's "take this
            # device out of service" -- would not be read. Constructing seeds
            # the manager from the durable sync table, which is the point.
            sync_states = None
            if commands_manager is not None:
                psm = commands_manager.get_or_create(device_id)
                if psm is not None:
                    sync_states = psm.get_all_property_sync_states()
            inputs = VMBuildInputs(
                name=name,
                node_id=node_id,
                active_alarm_count=active_alarm_count,
                has_unacknowledged=has_unacknowledged,
                node_status=node_status,
                sync_states=sync_states,
                is_detached=wp_config.is_detached if wp_config is not None else False,
            )
            cache.recompute_for_node(node, ctx, inputs=inputs)
        except Exception:
            log.exception("view-model rebuild failed for %s", device_id)

    return rebuild


def make_view_model_cache_handler(
    *,
    cache: ViewModelCache,
    node_registry: NodeRegistry,
    context_service: GatewayContextService,
    settings_service: GatewaySettingsService,
    alarm_registry: Any = None,
    commands_manager: Any = None,
    setup_incomplete_fn: Callable[[str], bool] | None = None,
) -> Callable[[StorePort, PollResult], None]:
    """Factory for the view-model cache post-ingest handler."""
    rebuild = _make_rebuild(
        cache=cache,
        node_registry=node_registry,
        context_service=context_service,
        settings_service=settings_service,
        alarm_registry=alarm_registry,
        commands_manager=commands_manager,
        setup_incomplete_fn=setup_incomplete_fn,
    )

    def handler(store: StorePort, result: PollResult) -> None:
        rebuild(store, result.device_id)

    return handler


def _on_the_next_loop_turn(fn: Callable[[], None]) -> None:
    """Run *fn* once the current synchronous step is over, or now if no loop runs."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        fn()
        return
    loop.call_soon(fn)


def make_alarm_transition_rebuilder(
    *,
    store: StorePort,
    cache: ViewModelCache,
    node_registry: NodeRegistry,
    context_service: GatewayContextService,
    settings_service: GatewaySettingsService,
    alarm_registry: Any = None,
    commands_manager: Any = None,
    setup_incomplete_fn: Callable[[str], bool] | None = None,
    defer: Callable[[Callable[[], None]], None] = _on_the_next_loop_turn,
) -> Callable[[str, Any], None]:
    """An alarm transition listener that rebuilds the device's cached VM.

    The VM carries the device's live alarm count, whether any is
    unacknowledged, and the status derived from them, read when it is built.
    The poll that builds it runs before the alarm handler and before the
    offline alarm, so without this a device that went offline (and is not
    polled again for a while) kept serving the count from before it went, and
    an acknowledgement, which has no poll at all, waited for the next one.

    The rebuild is deferred (by default to the next turn of the event loop,
    where every transition runs) because listeners are called while the
    alarm manager is still mid-change: an acknowledged alarm is still in the
    active set when they fire. Deferring also coalesces a burst: several
    transitions on one device before the deferred run rebuild it once.
    """
    rebuild = _make_rebuild(
        cache=cache,
        node_registry=node_registry,
        context_service=context_service,
        settings_service=settings_service,
        alarm_registry=alarm_registry,
        commands_manager=commands_manager,
        setup_incomplete_fn=setup_incomplete_fn,
    )
    pending: dict[str, None] = {}

    def flush() -> None:
        macs = list(pending)
        pending.clear()
        for mac in macs:
            rebuild(store, mac)

    def listener(_event_type: str, alarm: Any) -> None:
        node_id = getattr(alarm, "node_id", None)
        mac = getattr(alarm, "device_id", None) or (
            node_registry.device_for_node(node_id) if node_id else None
        )
        if not mac:
            return
        first = not pending
        pending[mac] = None
        if first:
            defer(flush)

    return listener
