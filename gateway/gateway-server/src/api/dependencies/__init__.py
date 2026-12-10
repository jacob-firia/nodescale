# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Dependencies barrel — re-exports all FastAPI Depends() factories.

Import pattern for routers:
    from src.api.dependencies import get_auth_manager, get_session_store
"""

from .alarm_deps import get_alarm_config_cache
from .alarm_registry_deps import get_alarm_registry
from .assertion_deps import (
    get_agent_token_registry,
    get_agent_trust_keys,
    get_assertion_replay_store,
    get_gateway_serial_id,
    get_key_store,
    get_trust_keyset,
)
from .asset_tag_deps import (
    get_asset_tag_demo_sightings,
    get_asset_tag_registry,
    get_asset_tag_repo,
    get_asset_tag_settings_repo,
)
from .auth_deps import get_auth_manager, get_current_user, get_session_store
from .bulk_commissioning_deps import get_bulk_commissioning_service
from .command_ring_deps import get_command_ring
from .commands_deps import get_command_service, get_commands_manager
from .commissioning_deps import get_commissioning_service, get_commissioning_summary_contributions
from .dev_deps import get_mocknet_manager
from .device_event_ring_deps import get_device_event_ring
from .device_registry_deps import (
    get_device_registry,
    get_node_index,
    get_node_registry,
)
from .event_log_deps import get_device_event_log
from .firmware_deps import (
    get_firmware_provider,
    get_mfota_service,
    get_mfota_update_service,
    get_rollout_coordinator,
    get_rollout_membership,
    mfota_service_if_any,
)
from .gateway_deps import (
    get_border_router_control,
    get_fget_payload_monitor,
    get_gateway_instance,
    get_gateway_service,
    get_gateway_settings_service,
    get_mesh_tuning_store,
    get_meshes,
    get_radio_files,
    get_radio_firmware,
    get_radio_protocols,
    get_radio_services,
    get_rcp_health_monitor,
)
from .mesh_service_deps import get_mesh_service
from .monitoring_deps import (
    get_dashboard_contributions,
    get_field_summary_window,
    get_monitoring_service,
    get_temp_trends_registry,
)
from .node_deps import (
    get_audit_log_repo,
    get_node_service,
)
from .observability_deps import (
    get_mesh_trend_service,
    get_observability_service,
)
from .overlay_deps import get_overlay_service
from .site_label import gateway_label
from .sync_event_port_deps import get_sync_event_port
from .system_deps import (
    get_host_network_client,
    get_host_time_client,
    get_registry_client,
)
from .view_model_cache_deps import get_view_model_cache
from .wisun_deps import (
    get_network_rename,
    get_network_switch,
    get_wisun_network_sources,
    get_wisun_operations,
    get_wsbrd_fake_radio,
    get_wsbrd_gate,
)

__all__ = [
    "gateway_label",
    "get_agent_token_registry",
    "get_agent_trust_keys",
    "get_alarm_config_cache",
    "get_alarm_registry",
    "get_assertion_replay_store",
    "get_asset_tag_demo_sightings",
    "get_asset_tag_registry",
    "get_asset_tag_repo",
    "get_asset_tag_settings_repo",
    "get_audit_log_repo",
    "get_auth_manager",
    "get_border_router_control",
    "get_bulk_commissioning_service",
    "get_command_ring",
    "get_command_service",
    "get_commands_manager",
    "get_commissioning_service",
    "get_commissioning_summary_contributions",
    "get_current_user",
    "get_dashboard_contributions",
    "get_device_event_log",
    "get_device_event_ring",
    "get_device_registry",
    "get_fget_payload_monitor",
    "get_field_summary_window",
    "get_firmware_provider",
    "get_gateway_instance",
    "get_gateway_serial_id",
    "get_gateway_service",
    "get_gateway_settings_service",
    "get_host_network_client",
    "get_host_time_client",
    "get_key_store",
    "get_mesh_service",
    "get_mesh_trend_service",
    "get_mesh_tuning_store",
    "get_meshes",
    "get_mfota_service",
    "get_mfota_update_service",
    "get_mocknet_manager",
    "get_monitoring_service",
    "get_network_rename",
    "get_network_switch",
    "get_node_index",
    "get_node_registry",
    "get_node_service",
    "get_observability_service",
    "get_overlay_service",
    "get_radio_files",
    "get_radio_firmware",
    "get_radio_protocols",
    "get_radio_services",
    "get_rcp_health_monitor",
    "get_registry_client",
    "get_rollout_coordinator",
    "get_rollout_membership",
    "get_session_store",
    "get_sync_event_port",
    "get_temp_trends_registry",
    "get_trust_keyset",
    "get_view_model_cache",
    "get_wisun_network_sources",
    "get_wisun_operations",
    "get_wsbrd_fake_radio",
    "get_wsbrd_gate",
    "mfota_service_if_any",
]
