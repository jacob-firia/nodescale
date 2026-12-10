# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Router barrel — assembles and exports all API routers.

Composite routers (nodes, firmware, gateway) are assembled here; a pack
assembles its own routers. Simple routers are re-exported directly from their
route files. Only the core's routers are here: every product imports this
barrel, so a pack's router here would load the pack into products without it.

Import pattern for app.py:
    from src.api.routers import auth_router, nodes_router, ...
"""

from fastapi import APIRouter

from .admin_routes import router as admin_router
from .agent_token_routes import router as agent_token_router
from .alarm_routes import router as alarms_router
from .asset_tag_routes import router as asset_tag_router
from .auth_routes import router as auth_router
from .bulk_commissioning_routes import router as _bulk_commissioning_routes_router
from .command_routes import router as _command_router
from .connector_routes import router as connector_router
from .dev_routes import router as dev_router
from .device_event_routes import router as _device_event_router
from .device_view_model_routes import router as _device_vm_router
from .diag_routes import router as diag_router
from .event_log_routes import router as _event_log_router
from .facts_routes import router as facts_router
from .firmware_activity_routes import router as _firmware_activity_router
from .firmware_delete_routes import router as _firmware_delete_router
from .firmware_multicast_routes import router as _firmware_multicast_router
from .firmware_multicast_update_routes import router as _firmware_multicast_update_router
from .firmware_rollout_routes import router as _firmware_rollout_router
from .firmware_settings_routes import router as _firmware_settings_router
from .firmware_upload_routes import router as _firmware_upload_router
from .gateway_mesh_routes import router as _gateway_mesh_router
from .gateway_settings_routes import router as _gateway_settings_router
from .gateway_wisun_routes import router as _gateway_wisun_router
from .me_routes import router as me_router
from .monitoring_routes import router as monitoring_router
from .node_advanced_routes import router as _advanced_router
from .node_fleet_properties_routes import router as _fleet_properties_router
from .node_routes_alarms import router as _wp_alarms_router
from .node_routes_asset_tags import router as _wp_asset_tags_router
from .node_routes_cmd import router as _cmd_router
from .node_routes_device import router as _device_router
from .node_routes_links import router as _links_router
from .node_routes_list import router as _list_router
from .node_routes_log import router as _wp_node_log_router
from .node_routes_mutations import router as _mutations_router
from .node_routes_notes import router as _wp_notes_router
from .node_routes_poll_schedule import router as _wp_poll_schedule_router
from .node_routes_topology import router as _topology_router
from .observability_routes import router as observability_router
from .overlay_routes import router as overlays_router
from .setup_routes import router as setup_router
from .site_routes import router as site_router
from .system_routes import router as system_router
from .users_routes import router as users_router
from .welcome_routes import router as welcome_router

# --- Gateway composite router ---
gateway_router = APIRouter(prefix="/api/v1/gateway", tags=["Gateway"])
gateway_router.include_router(_gateway_settings_router)
gateway_router.include_router(_gateway_mesh_router)
gateway_router.include_router(_gateway_wisun_router)

# --- Bulk commissioning composite router ---
bulk_commissioning_router = APIRouter(prefix="/api/v1/bulk-commissioning", tags=["BulkCommissioning"])
bulk_commissioning_router.include_router(_bulk_commissioning_routes_router)

# --- Nodes composite router ---
nodes_router = APIRouter(prefix="/api/v1/nodes", tags=["Nodes"])
# The bulk property route is not here: its response model is composed per
# product, so the composition root mounts it (``build_node_bulk_router``).
# The literal /properties path must win over /{node_id}
nodes_router.include_router(_fleet_properties_router)
nodes_router.include_router(_topology_router)
nodes_router.include_router(_list_router)
nodes_router.include_router(_wp_alarms_router)
nodes_router.include_router(_mutations_router)
nodes_router.include_router(_device_router)
nodes_router.include_router(_advanced_router)
nodes_router.include_router(_cmd_router)
nodes_router.include_router(_links_router)
nodes_router.include_router(_event_log_router)
nodes_router.include_router(_wp_asset_tags_router)
# A pack's routes under this prefix are not included here: riding this composite
# would mount them on every product. A pack mounts them on a router of its own
# that reproduces this prefix and tag.
nodes_router.include_router(_wp_notes_router)
nodes_router.include_router(_wp_node_log_router)
nodes_router.include_router(_wp_poll_schedule_router)

# --- Firmware composite router ---
firmware_router = APIRouter(prefix="/api/v1/firmware", tags=["Firmware"])
firmware_router.include_router(_firmware_rollout_router)
firmware_router.include_router(_firmware_upload_router)
firmware_router.include_router(_firmware_delete_router)
firmware_router.include_router(_firmware_settings_router)
firmware_router.include_router(_firmware_activity_router)
firmware_router.include_router(_firmware_multicast_router)
firmware_router.include_router(_firmware_multicast_update_router)

# --- Devices composite router ---
# Hosts the canonical per-device view-model reads (``/view-models`` list +
# ``/{device_id}/view-model`` single) alongside the unified-commands
# observability paths (``/{device_id}/events`` and ``/{device_id}/commands``).
# Neither sub-router carries a built-in prefix, so both mount under
# ``/api/v1/devices`` here. The VM router is included first; its paths don't
# collide with the event router's ``/{device_id}/events`` + ``/{device_id}/commands``.
devices_router = APIRouter(prefix="/api/v1/devices", tags=["Devices"])
devices_router.include_router(_device_vm_router)
devices_router.include_router(_device_event_router)

# --- Commands router (unified-commands cross-cutting list) ---
# ``_command_router`` carries its own ``prefix="/api/v1/commands"`` so the
# pattern matches the simple-router re-export style used elsewhere;
# wrapping it in another prefixed router would
# double-mount under ``/api/v1/commands/api/v1/commands/...``.
commands_router = _command_router

__all__ = [
    "admin_router",
    "agent_token_router",
    "alarms_router",
    "asset_tag_router",
    "auth_router",
    "bulk_commissioning_router",
    "commands_router",
    "connector_router",
    "dev_router",
    "devices_router",
    "diag_router",
    "facts_router",
    "firmware_router",
    "gateway_router",
    "me_router",
    "monitoring_router",
    "nodes_router",
    "observability_router",
    "overlays_router",
    "setup_router",
    "site_router",
    "system_router",
    "users_router",
    "welcome_router",
]
