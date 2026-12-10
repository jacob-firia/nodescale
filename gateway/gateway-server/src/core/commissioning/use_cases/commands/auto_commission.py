# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Auto-commission use case — create a NodeConfig for unknown devices.

Called from the ingestion chain when a device_id has no NodeConfig in
the StorePort. Creates DB records (NodeModel + AuditLogModel) and adds a
NodeConfig to the StorePort so subsequent chain handlers can find it.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.core.commissioning.discovered_defaults import record_discovered_device_defaults
from src.core.devices.node_queries import get_all_configs, get_config_by_device_id
from src.core.devices.records import NodeConfig
from src.core.devices.rules.geo import DEFAULT_NAME_PATTERN, calculate_pyramid_position, get_next_node_name
from src.core.devices.use_cases.commands.commands_domain import merge_nv_config
from src.core.gateway.use_cases.services.gateway_service import GatewayConfigService
from src.infrastructure.config import get_settings
from src.infrastructure.persistence.models.gateway_models import GatewaySettingsModel
from src.infrastructure.persistence.models.node_models import AuditLogModel, NodeModel
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
    from src.core.devices.ports import MeshServicePort, StorePort

log = logging.getLogger(__name__)


def _push_allocated_position(
    store: StorePort,
    mesh_service: MeshServicePort | None,
    node_id: str,
    lat: float,
    lng: float,
    source: tuple[Any, Any] | None,
) -> None:
    """Write the pyramid position to the device as an ordinary property write.

    ``source`` is the provenance tuple the caller wants recorded against the
    write, passed in untyped on purpose: naming the observability taxonomy here
    would make this bounded context depend on that one, and commissioning has
    no business knowing how writes are attributed.

    Failure here must not un-commission the node. The position is already
    on the stored record, so a failed push costs a placement on the device, not
    the node itself — and the operator can re-enter it from the device page.
    """
    if mesh_service is None:
        return
    from src.core.devices.use_cases.commands.set_device_properties import set_device_properties

    try:
        set_device_properties(
            store,
            mesh_service,
            node_id,
            {NODE_SET: {"lat": round(lat * 1e7), "lon": round(lng * 1e7)}},
            source=source,
        )
    except Exception:
        log.exception("Failed to push the auto-allocated position for %s", node_id)


def auto_commission_node(
    store: StorePort,
    db: Session,
    alarm_registry: AlarmRegistry,
    device_id: str,
    mesh_service: MeshServicePort | None = None,
    position_source: tuple[Any, Any] | None = None,
) -> str | None:
    """Auto-commission a new node.

    Creates a NodeModel in the database, a NodeConfig in the StorePort,
    and an AlarmManager in the AlarmRegistry. Once the NodeConfig is
    stored, every pack records its defaults for the new node
    (``src.core.commissioning.discovered_defaults``).

    Args:
        store: In-memory StorePort for NodeConfig records
        db: SQLAlchemy database session
        alarm_registry: AlarmRegistry for creating per-node AlarmManagers
        device_id: MAC address of the device to commission
        mesh_service: Mesh write port used to send the allocated position to
            the device. Omit and the position is stored but never pushed.
        position_source: Provenance tuple recorded against that write.

    Returns:
        node_id if created, None if skipped (already exists)
    """
    # Skip if device is already commissioned
    if get_config_by_device_id(store, device_id) is not None:
        return None

    try:
        settings = get_settings()

        # One pass through the store: the node count (for pyramid placement and the
        # audit-log index) and the set of existing names (used by get_next_node_name's
        # max+1 allocator). The record id is opaque: nothing here reads its prefix.
        all_configs = list(get_all_configs(store))
        auto_count = len(all_configs)
        existing_names = {c.name for c in all_configs if c.name}

        # Generate sequential node ID and name
        node_id = f"node-{device_id}"
        node_name = get_next_node_name(existing_names)

        # Defense in depth: max-based allocator already returns a name strictly
        # greater than every default name in `existing_names`, so this loop never bumps
        # under normal operation. It exists to survive future async rewrites,
        # partial store hydration during startup, or any manual DB insert that
        # bypassed the store. Capped at 100 attempts so adversarial input can't
        # produce an infinite loop.
        n_attempts = 0
        while node_name in existing_names and n_attempts < 100:
            match = DEFAULT_NAME_PATTERN.match(node_name)
            next_n = int(match.group(1)) + 1 if match else 1
            node_name = f"N-{next_n}"
            n_attempts += 1
        if n_attempts >= 100:
            log.error(
                "auto_commission name allocator exhausted 100 attempts; falling back",
                extra={"device_id": device_id, "candidate": node_name},
            )
            # Fallback shape mirrors the PK so the DB-level UNIQUE on
            # node_id guarantees no collision. Intentionally ugly so
            # operators rename it rather than silently accepting drift.
            node_name = node_id

        # Get gateway location using same logic as API endpoint
        db_settings = db.query(GatewaySettingsModel).first()
        defaults = GatewayConfigService.get_default_config(settings)
        gateway_config = GatewayConfigService.merge_with_defaults(
            db_settings.gateway_lat if db_settings else None,
            db_settings.gateway_lng if db_settings else None,
            db_settings.gateway_timezone if db_settings else None,
            db_settings.site_name if db_settings else None,
            defaults,
        )

        # Place the device in the formation beside the site. A site whose
        # location is not set has nowhere to place it beside: the device gets
        # no position, and the install tech sets one when commissioning it.
        position: tuple[float, float] | None = None
        if gateway_config.lat is not None and gateway_config.lng is not None:
            position = calculate_pyramid_position(gateway_config.lat, gateway_config.lng, auto_count)

        # Create database entry. commissioned_at/commissioned_by stay NULL —
        # they are stamped by the commissioning wizard when the device is
        # actually commissioned. Whether it *is* commissioned is the device's
        # own ``node.commissioned``, which a freshly discovered node reports
        # false until someone puts it into service.
        db_node = NodeModel(
            node_id=node_id,
            device_id=device_id,
            name=node_name,
        )
        db.add(db_node)

        # Create audit log
        audit = AuditLogModel(
            timestamp=datetime.now(UTC),
            user="auto-demo",
            action="auto_commission_node",
            target=node_id,
            details={
                "device_id": device_id,
                "name": node_name,
                "position": {"lat": position[0], "lng": position[1]} if position else None,
                "gateway_position": {
                    "lat": gateway_config.lat,
                    "lng": gateway_config.lng,
                },
                "pyramid_index": auto_count,
            },
        )
        db.add(audit)
        db.commit()

        # Create NodeConfig in StorePort.
        #
        # Position is stored exclusively in nv_config["node"] as
        # decimicrodegrees (degrees * 1e7) so resolve_node_latlng can serve
        # auto-commissioned nodes. merge_nv_config is used for symmetry with the
        # property write path (set_device_properties); for a brand-new node the
        # base config dict is empty.
        nv_config = (
            merge_nv_config(None, {NODE_SET: {"lat": round(position[0] * 1e7), "lon": round(position[1] * 1e7)}})
            if position
            else {}
        )
        config = NodeConfig(
            node_id=node_id,
            device_id=device_id,
            name=node_name,
            nv_config=nv_config,
        )
        store.put(NodeConfig, node_id, config, source="auto_commission")
        record_discovered_device_defaults(store, db, node_id)

        # Send the allocated position to the device through the ordinary write
        # path, which is what creates the sync state that delivers it and the
        # table row that survives a restart. Storing it on the record alone
        # would leave the gateway holding a position the device never receives,
        # since nothing replays the record to the device on its first poll.
        if position:
            _push_allocated_position(store, mesh_service, node_id, position[0], position[1], position_source)

        # Create AlarmManager in registry
        alarm_registry.get_or_create(node_id)

        log.info(
            "Auto-commissioned node %s (ID: %s) for node %s at %s",
            node_name,
            node_id,
            device_id,
            f"({position[0]:.6f}, {position[1]:.6f}) beside the site"
            if position
            else "no position: site location not set",
        )

    except Exception:
        log.exception("Failed to auto-commission node %s", device_id)
        db.rollback()
        return None
    else:
        return node_id
