# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Write-side handler: recompute view models on desired-property writes.

Hooks into ``MeshServicePort.register_write_observer`` so every desired
write to a watched property triggers an immediate per-node VM recompute.
The recomputed VM picks up the new desired value through the
optimistic-overlay path in the pack's view-model builder and
the state-chain resolver, so the next view-model GET -- the one the
client makes right after its write -- shows the operator's command as
pending, without waiting for the next CoAP poll.

Filtered by ``watched_properties`` (set of ``(feature_set, prop)``
tuples) so unrelated property writes (battery thresholds, calibration,
etc.) keep their existing post-poll-ack behaviour. The composition root
watches the core's own writes (:data:`CORE_OPTIMISTIC_WRITES`) and each
pack's, which its write policies list under ``optimistic``.

Exceptions raised inside the cache or builders are caught and logged;
they MUST NOT propagate up the write chain (would break the canonical
write path).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.core.devices.constants.commissioned_property import (
    COMMISSIONED_FEATURE_SET,
    COMMISSIONED_PROPERTY,
)
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.devices.aggregate.view_model_cache import ViewModelCache
    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.ports import StorePort
    from src.core.devices.rules.node_view_model_base import NodeViewModelBase
    from src.core.devices.use_cases.services.gateway_context_service import (
        GatewayContextService,
    )
    from src.core.gateway.use_cases.services.gateway_settings_service import (
        GatewaySettingsService,
    )

log = logging.getLogger(__name__)

#: The core's writes that rebuild the device's view model at once.
CORE_OPTIMISTIC_WRITES: frozenset[tuple[str, str]] = frozenset(
    {
        # A reboot or a firmware update makes the device go quiet on purpose,
        # and the poll that would show it is skipped while it is expected
        # down, so the view model must carry that state from the write.
        (NODE_SET, "rebootTmo"),
        (NODE_SET, "fwMainSet"),
        (NODE_SET, "fwCoprocSet"),
        # Taking a device out of service replaces its whole state chain, so
        # the card has to change on the click rather than a poll cycle later:
        # an operator who sees nothing happen clicks again.
        (COMMISSIONED_FEATURE_SET, COMMISSIONED_PROPERTY),
    }
)


def make_device_vm_rebuilder(  # noqa: C901  # one rebuild gathers every input a poll would
    *,
    cache: ViewModelCache,
    node_registry: NodeRegistry,
    context_service: GatewayContextService,
    settings_service: GatewaySettingsService,
    store: StorePort | None = None,
    device_registry: Any = None,
    alarm_registry: Any = None,
    setup_incomplete_fn: Callable[[str], bool] | None = None,
) -> Callable[[str], None]:
    """Factory for a callable that rebuilds one device's cached view model now.

    The rebuild a poll would do, with the inputs a poll would gather: the
    device's context, its sync states (the optimistic overlay), its stored
    name and node id, and alarm summary. For a change that is
    true the moment it is accepted, a desired write or a rename, so the next
    read shows it instead of the device's next poll.

    The ``device_registry`` parameter is used to resolve the ``Device``
    aggregate (which carries ``.commands`` -- the PSM). The bare ``Node``
    from ``node_registry`` does NOT carry a PSM, so without this lookup
    the per-device ctx would be missing ``sync_states`` and the
    optimistic overlay would never fire.

    Exceptions are caught and logged: a rebuild is a side effect of a write
    that has already succeeded, and must never fail it.

    ``setup_incomplete_fn`` is given only for a product that turns on the setup
    status option; the VM's status then reads ``pending`` while the node's
    commissioning checklist is incomplete.
    """

    def rebuild(device_id: str) -> None:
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
            # The bare Node from node_registry does not carry the PSM
            # (it's on the Device aggregate). Look up the PSM via the
            # device_registry and stitch its sync_states into the ctx so
            # the optimistic overlay fires for this just-written property.
            write_sync_states = None
            if device_registry is not None:
                device = None
                getter = getattr(device_registry, "get", None)
                if callable(getter):
                    try:
                        device = getter(device_id)
                    except Exception:  # noqa: BLE001  # pre-existing defensive catch in transport boundary
                        device = None
                psm = getattr(device, "commands", None) if device is not None else None
                if psm is not None and hasattr(psm, "get_all_property_sync_states"):
                    write_sync_states = psm.get_all_property_sync_states()
                    if write_sync_states:
                        # Mutate the dict-shaped ctx in place. ``build_for_node``
                        # already returns a fresh copy so we don't trample
                        # shared state.
                        try:
                            ctx["sync_states"] = write_sync_states  # type: ignore[index]
                        except Exception:
                            log.exception("Failed to set sync_states on ctx")
            name: str | None = None
            node_id: str | None = None
            is_detached = False
            if store is not None:
                wp_config = get_config_by_device_id(store, device_id)
                if wp_config is not None:
                    name = wp_config.name
                    node_id = wp_config.node_id
                    is_detached = wp_config.is_detached
            active_alarm_count, has_unacknowledged, node_status = derive_node_alarm_summary(
                alarm_registry=alarm_registry,
                node_id=node_id,
                is_online=node.is_online,
                feature_data=node.get_feature_data,
                setup_incomplete=bool(setup_incomplete_fn and node_id and setup_incomplete_fn(node_id)),
            )
            inputs = VMBuildInputs(
                name=name,
                node_id=node_id,
                active_alarm_count=active_alarm_count,
                has_unacknowledged=has_unacknowledged,
                node_status=node_status,
                sync_states=write_sync_states or None,
                is_detached=is_detached,
            )
            cache.recompute_for_node(node, ctx, inputs=inputs)
        except Exception:
            log.exception("view-model rebuild failed for %s", device_id)

    return rebuild


def make_name_change_observer(
    *,
    cache: ViewModelCache,
    rebuild: Callable[[str], None],
    setup_incomplete_fn: Callable[[str], bool] | None = None,
) -> Callable[[str, Any, str | None], None]:
    """Store observer for node configs: rebuild a renamed device's view model.

    A view model captures the display name when it is built, and only a poll
    rebuilds it, so without this a rename would leave the old name on every
    surface for a poll and then a screen's refetch interval. The observer runs inside the store write,
    before the rename's response, so the next read carries the new name.

    The same holds for the detached flag an operator toggles on the config.

    It compares the stored name and flag with the ones the cached view model shows and
    rebuilds only on a difference: config writes are frequent, and a rebuild
    for one that changed nothing the view model shows would be wasted work.

    With ``setup_incomplete_fn`` (a product that turns on the setup status
    option) the same holds for the Setup status: a node's name and its service
    stamp are on its config, so a write that finishes or reopens its checklist
    rebuilds a view model whose status says otherwise. A status above Setup
    (offline, an alarm) is left alone: setup cannot change it.
    """

    def setup_disagrees(vm: NodeViewModelBase, node_id: str) -> bool:
        if setup_incomplete_fn is None or vm.node_status not in ("pending", "normal"):
            return False
        return (vm.node_status == "pending") != setup_incomplete_fn(node_id)

    def observer(_key: str, record: Any, _source: str | None) -> None:
        if record is None:
            return
        vm = cache.get_node_vm(record.node_id)
        if vm is None:
            return
        name = getattr(record, "name", None)
        renamed = name is not None and vm.name != name
        detached = getattr(record, "is_detached", None)
        toggled = detached is not None and vm.is_detached != detached
        if renamed or toggled or setup_disagrees(vm, record.node_id):
            rebuild(record.device_id)

    return observer


def make_write_recompute_handler(
    *,
    cache: ViewModelCache,
    node_registry: NodeRegistry,
    context_service: GatewayContextService,
    settings_service: GatewaySettingsService,
    store: StorePort | None = None,
    device_registry: Any = None,
    alarm_registry: Any = None,
    setup_incomplete_fn: Callable[[str], bool] | None = None,
    watched_properties: frozenset[tuple[str, str]] = frozenset(),
) -> Callable[..., None]:
    """Factory for the desired-property write observer.

    ``watched_properties`` is a frozenset of ``(feature_set, prop)``
    tuples. The handler returns immediately for any write outside this
    set, so the observer can be registered globally without paying
    recompute cost for unrelated writes.

    The returned callable matches the ``MeshServicePort`` write-observer
    signature: ``(device_id, feature_set, prop, value, **kwargs)``. The
    ``source`` kwarg used by other observers is ignored here — the source
    attribution lives on the ``PropertySyncState`` itself, which the
    recomputed VM reads via the optimistic overlay. The rebuild itself is
    ``make_device_vm_rebuilder``'s.
    """

    rebuild = make_device_vm_rebuilder(
        cache=cache,
        node_registry=node_registry,
        context_service=context_service,
        settings_service=settings_service,
        store=store,
        device_registry=device_registry,
        alarm_registry=alarm_registry,
        setup_incomplete_fn=setup_incomplete_fn,
    )

    def handler(
        device_id: str,
        feature_set: str,
        prop: str,
        _value: Any,
        **_kwargs: Any,
    ) -> None:
        if (feature_set, prop) not in watched_properties:
            return
        rebuild(device_id)

    return handler
