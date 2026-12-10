# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Monitoring service - dashboard operations and aggregation."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Optional

import psutil

from src.core.devices.rules.device_classification import node_has_role, role_for_kind, role_matches, roles_from_features
from src.core.devices.use_cases.queries.get_dashboard_stats import DashboardFleet

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from src.core.alarms.use_cases.alarm_manager import AlarmManager, AlarmRegistry
    from src.core.devices.node_domain import Node, NodeRegistry
    from src.core.devices.ports import MeshServicePort, StorePort
    from src.core.devices.schemas.monitoring_responses import DashboardStatsResponse

log = logging.getLogger(__name__)


def _is_kind(node: Node | None, kind: str) -> bool:
    """Whether a live node carries the role of this registered kind; never, for a kind no pack registers."""
    role = role_for_kind(kind)
    return node is not None and role is not None and node_has_role(node, role)


class MonitoringService:
    """Service layer for monitoring dashboard operations."""

    def __init__(
        self,
        store: Optional[StorePort] = None,
        alarm_registry: Optional[AlarmRegistry] = None,
        mesh_service: Optional[MeshServicePort] = None,
        gateway_context_service: Any = None,
        node_registry: Optional[NodeRegistry] = None,
        view_model_cache: Any = None,
        settings_service: Any = None,
    ) -> None:
        """Initialize monitoring service.

        Args:
            store: StorePort instance for accessing node configs and node data
            alarm_registry: AlarmRegistry for active alarm counts
            mesh_service: Optional MeshServicePort for mesh node access
            gateway_context_service: Optional GatewayContextService the inline
                view-model build reads each device's context from (the app's
                composed one, which the cache rebuilds with)
            node_registry: Optional NodeRegistry; when provided, used for feature
                data lookups instead of StorePort (dual-path during migration).
            view_model_cache: Optional ViewModelCache; when enabled, the headline
                node counts read the cached per-device view models.
            settings_service: Optional GatewaySettingsService consulted for the
                view_model_cache_enabled operator flag.
        """
        self._store = store
        self._alarm_registry = alarm_registry
        self._mesh_service = mesh_service
        self._gateway_context_service = gateway_context_service
        self._node_registry = node_registry
        self._view_model_cache = view_model_cache
        self._settings_service = settings_service

    def _node_vms(self) -> list[Any]:
        """Canonical per-device view models: cache when enabled, inline build otherwise.

        Mirrors the /view-models route contract: the cache is an operator-facing
        feature flag, so the inline path (the same builder the route falls back
        to) must exist alongside it until the cache becomes mandatory.
        """
        cache = self._view_model_cache
        settings = self._settings_service
        if cache is not None and settings is not None and settings.get_view_model_cache_enabled():
            return cache.all_node_vms()
        if self._node_registry is None:
            return []
        from src.core.devices.use_cases.queries.get_device_view_models import (
            get_device_view_models,
        )

        return get_device_view_models(
            node_registry=self._node_registry,
            store=self._store,
            gateway_context_service=self._gateway_context_service,
            alarm_registry=self._alarm_registry,
        )

    def get_dashboard_stats(
        self,
        kind_filters: Mapping[str, bool] | None = None,
        role: Optional[str] = None,
    ) -> DashboardStatsResponse:
        """Get the core's dashboard statistics, computed from scratch.

        What the packs add to the dashboard is applied by
        ``get_dashboard_stats_query``, which the route calls.

        Args:
            kind_filters: Each device kind's filter: the kind, and whether the
                device must carry that kind's role.
            role: Filter by canonical capability role name (features_desc.py:ROLES),
                optionally negated with a leading ``!``.

        Returns:
            Dashboard statistics including node counts, alarms, and
            system metrics.
        """
        return self.dashboard_at(self.dashboard_fleet_part(kind_filters, role))

    def dashboard_fleet_part(
        self,
        kind_filters: Mapping[str, bool] | None = None,
        role: Optional[str] = None,
    ) -> DashboardFleet:
        """The part of the dashboard that changes only when a device or a config does.

        The headline counts, and which devices the filters select. A memo keyed
        on the view-model cache's version and the configuration can hold it;
        everything else in the dashboard is read per request by ``dashboard_at``.
        """
        from src.core.alarms.use_cases.queries.alarm_scope import is_config_in_alarm_scope
        from src.core.devices.node_queries import get_all_configs
        from src.core.devices.rules.operational_rules import administratively_enabled_devices

        configs = get_all_configs(self._store) if self._store else []

        # The role filter reads the device's open role map -- every role whose
        # discriminator features it has reported -- rather than its classified
        # kind, so a secondary role, which never wins classification, is
        # filterable here. Negation (``role=!<role>``) is
        # handled by ``role_matches``. A device with no live Node has reported
        # nothing and carries no role.
        if role is not None:
            selected_by_role = []
            for cfg in configs:
                node = self._node_registry.get(cfg.device_id) if self._node_registry is not None else None
                feature_sets = node.get_all_feature_data() if node is not None else {}
                if role_matches(role, roles_from_features(feature_sets.keys())):
                    selected_by_role.append(cfg)
            configs = selected_by_role

        # Each kind's check uses the canonical discriminators of the kind's role
        # on the live Node (every feature set the role names, not just one).
        # The kinds are independent -- a hybrid device carrying two kinds'
        # roles passes both kinds' filters -- which is why there is one filter
        # per kind, and why they do not reduce to the single `role` filter above.
        if kind_filters:
            selected = []
            for cfg in configs:
                node = self._node_registry.get(cfg.device_id) if self._node_registry is not None else None
                if all(_is_kind(node, kind) == wanted for kind, wanted in kind_filters.items()):
                    selected.append(cfg)
            configs = selected

        # Node counts describe the equipment the site is relying on: a device
        # the operator parked for repair is not a device that is down. Service
        # state and online-ness come from the canonical per-device view models,
        # so this headline and every roster agree by construction; role
        # filtering stays on the live Node's capability check above (a hybrid
        # device passes two kinds' filters, which a single VM kind cannot
        # express). Devices known from a previous run are seeded at boot and
        # get a view model there, so this count does not climb from near zero
        # as a restarted gateway re-hears its fleet; a device this gateway has
        # genuinely never seen still has no view model and is not counted. The
        # selected devices keep every device, so what a pack reads from them is
        # unaffected -- only the headline counts narrow, and they
        # say by how much (``out_of_service_nodes``), so a screen that
        # leaves the parked rows out can say so.
        vms_by_mac = {vm.mac_address: vm for vm in self._node_vms()}
        selected_vms = [vms_by_mac[cfg.device_id] for cfg in configs if cfg.device_id in vms_by_mac]
        served_vms = administratively_enabled_devices(selected_vms)
        total_nodes = len(served_vms)
        online_count = sum(1 for vm in served_vms if vm.is_online)
        device_filtered = role is not None or bool(kind_filters)
        return DashboardFleet(
            total_nodes=total_nodes,
            online_nodes=online_count,
            offline_nodes=total_nodes - online_count,
            # Devices inside a gateway-initiated reboot or firmware-install
            # window. Their silence is planned, so the Devices Online tile
            # leaves them out of its denominator, as the mesh badge does --
            # otherwise a rollout would grade the tile down while the badge
            # beside it stays green.
            expected_down_nodes=sum(1 for vm in served_vms if vm.expected_down_state is not None),
            device_ids=tuple(cfg.device_id for cfg in configs),
            out_of_service_nodes=len(selected_vms) - len(served_vms),
            # The alarms counted are the alarm list's: a row the operator took
            # out of service has its alarms on its own pages, not in the site's
            # count. The same rule as the Active Alarms tile, the sidebar badge
            # and the heartbeat, so the breakdown cannot disagree with them.
            alarm_node_ids=tuple(
                cfg.node_id for cfg in configs if is_config_in_alarm_scope(cfg, self._node_registry)
            ),
            device_filtered=device_filtered,
        )

    def dashboard_at(self, fleet: DashboardFleet) -> DashboardStatsResponse:
        """The core's dashboard: the fleet part, with what is read per request.

        Alarm counts and host metrics are read as they stand now. Neither can
        be memoized on the fleet's version: an alarm's current value is updated
        in place, and the host metrics move on their own.

        Args:
            fleet: The counts and the selected devices.
        """
        # The alarms in scope, by severity; the count is their sum, so the
        # breakdown and the total are one set of alarms.
        alarms_by_severity = self._compute_alarms_by_severity(self._managers_in_scope(fleet))
        total_active_alarms = sum(alarms_by_severity.values())

        # System metrics
        system_metrics = self._collect_system_metrics()

        from src.core.devices.schemas.monitoring_responses import (
            DashboardStatsResponse,
            SystemMetricsResponse,
        )

        return DashboardStatsResponse(
            total_nodes=fleet.total_nodes,
            online_nodes=fleet.online_nodes,
            offline_nodes=fleet.offline_nodes,
            expected_down_nodes=fleet.expected_down_nodes,
            out_of_service_nodes=fleet.out_of_service_nodes,
            active_alarms=total_active_alarms,
            alarms_by_severity=alarms_by_severity,
            system_metrics=SystemMetricsResponse(**system_metrics),
        )

    def _managers_in_scope(self, fleet: DashboardFleet) -> list[AlarmManager]:
        """The alarm managers of the fleet's in-scope nodes, and the site's when unfiltered."""
        from src.core.alarms.use_cases.queries.alarm_scope import site_alarm_manager

        registry = self._alarm_registry
        if registry is None:
            return []
        managers = [m for m in (registry.get(wid) for wid in fleet.alarm_node_ids) if m is not None]
        site = site_alarm_manager(registry, node_id=None, device_filtered=fleet.device_filtered)
        if site is not None:
            managers.append(site)
        return managers

    def _compute_alarms_by_severity(self, managers: Iterable[AlarmManager] | None = None) -> dict[str, int]:
        """Derive severity distribution from the active alarms of these managers.

        ``None`` reads every manager in the registry; the dashboard passes the
        managers in scope (``_managers_in_scope``).

        Delegates to the shared 3-tier classifier (``classify_alarm_severity_from_state``,
        alarm_domain) — the single source of truth for the severity model that the
        alarm-event telemetry emitter also uses: threshold magnitude for a threshold
        alarm, type-based (hardware/safety = critical, else warning) for every other.
        """
        from src.core.alarms.use_cases.alarm_domain import is_annunciated_alarm
        from src.core.alarms.use_cases.alarm_manager import classify_alarm_severity_from_state

        counts: dict[str, int] = {"info": 0, "warning": 0, "critical": 0}
        if not self._alarm_registry:
            return counts
        if managers is None:
            managers = self._alarm_registry.all_managers().values()

        for manager in managers:
            for alarm in manager.active_alarms.values():
                if not is_annunciated_alarm(alarm):
                    continue  # returned to normal: a record, not an alarm

                severity = classify_alarm_severity_from_state(
                    alarm_type=alarm.alarm_type,
                    threshold_trip=alarm.threshold_trip,
                    current_value=alarm.current_value,
                    alarm=alarm,
                )
                counts[severity] = counts.get(severity, 0) + 1

        return counts

    def _collect_system_metrics(self) -> dict[str, Any]:
        """Collect system resource metrics.

        Returns:
            Dictionary with cpu_usage, memory_usage, disk_usage (floats),
            and network_latency (float | None).
        """
        try:
            # interval=None is non-blocking (interval=0.1 slept the event
            # loop 100 ms per request). It reports utilization since the
            # previous call — under a periodic dashboard poll, a truer
            # average than a 100 ms spot sample. First-ever call reads 0.0.
            cpu_usage = psutil.cpu_percent(interval=None)
            memory_usage = psutil.virtual_memory().percent
            disk_usage = psutil.disk_usage("/").percent
        except Exception as e:  # noqa: BLE001
            log.warning("Failed to collect system metrics: %s", e)
            cpu_usage = 0.0
            memory_usage = 0.0
            disk_usage = 0.0

        return {
            "cpu_usage": cpu_usage,
            "memory_usage": memory_usage,
            "disk_usage": disk_usage,
            "network_latency": None,
        }
