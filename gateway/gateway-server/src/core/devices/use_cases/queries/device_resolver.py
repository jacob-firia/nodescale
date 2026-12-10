# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Device resolver — composes a full device view on demand.

Called by API endpoints to build a complete picture of a single device
from all data sources: NodeConfig (identity), DeviceRecord (connectivity),
and FeatureSetData (per-feature-set raw dicts hydrated into entities).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from src.core.devices.entities import (
    ConnectivityEntity,
    NodeEntity,
    PowerEntity,
)
from src.core.devices.records import NodeConfig
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from src.core.devices.node_domain import ConnectivityState, MotionObservation, NodeRegistry
    from src.core.devices.ports import StorePort
    from src.core.devices.use_cases.property_sync_manager import CommandsManager


# ---------------------------------------------------------------------------
# Entity factory map: feature name -> entity class with from_feature_data().
# Only the core's own feature sets are hydrated here; a pack reads its sets
# from ``raw_feature_sets`` with its own entities.
# ---------------------------------------------------------------------------

_ENTITY_FACTORIES: dict[str, Any] = {
    NODE_SET: NodeEntity,
    "pwr": PowerEntity,
}

# Map feature names to ResolvedDevice field names
_FEATURE_TO_FIELD: dict[str, str] = {
    NODE_SET: "node_entity",
    "pwr": "pwr",
}


@dataclass(frozen=True, slots=True)
class ResolvedDevice:
    """Composed device view -- all feature entities + config + connectivity."""

    node_id: str
    device_id: str
    name: str
    device_type: str
    connectivity: ConnectivityEntity | None
    feature_set_names: list[str]
    # Feature set entities (None if not present on device)
    node_entity: NodeEntity | None
    pwr: PowerEntity | None
    # Raw feature set dicts (for endpoints needing key transformation)
    raw_feature_sets: dict[str, dict[str, Any]]
    # Per-property sync states: {feature_set: {prop_name: PropertySyncState}}
    # Populated when commands_manager is passed to resolve_device()
    sync_states: dict[str, dict[str, Any]]
    # Inter-poll motion value change from the Node; None when the device has no
    # node yet. Device-state resolution needs it to tell a moving device from a
    # still one, so any endpoint resolving state must pass it on.
    motion: MotionObservation | None = None
    # When each reported property was last on the wire, mirroring
    # raw_feature_sets: {feature_set: {prop_name: epoch}}. A property in
    # raw_feature_sets with no stamp here was hydrated gateway-side.
    reported_at: dict[str, dict[str, float]] = field(default_factory=dict)
    # When the gateway's record put the node in service; None while it is not.
    commissioned_at: float | None = None


def _build_connectivity(conn: ConnectivityState) -> ConnectivityEntity:
    """Bridge ConnectivityState (from Node) to ConnectivityEntity."""
    return ConnectivityEntity.from_raw(
        status=conn.status,
        poll_count=conn.poll_count,
        response_count=conn.response_count,
        failed_polls=conn.failed_polls,
        last_seen=conn.last_seen,
        uri=conn.uri,
        rssi=-255,
    )


def _hydrate_entity(feature_name: str, data: dict[str, Any]) -> Any:
    """Call from_feature_data() on the appropriate entity class."""
    entity_cls = _ENTITY_FACTORIES.get(feature_name)
    if entity_cls is None:
        return None
    return entity_cls.from_feature_data(data)


def resolve_device(
    node_id: str,
    store: StorePort,
    node_registry: NodeRegistry | None = None,
    commands_manager: CommandsManager | None = None,
) -> ResolvedDevice | None:
    """Compose a full device view from all data sources.

    1. NodeConfig lookup (by node_id) -> device_id
    2. DeviceRecord lookup (by device_id) -> connectivity, feature set names
    3. For each feature set -> fetch raw dict from feature set store
    4. Hydrate entities via from_feature_data()
    5. Return ResolvedDevice
    """
    # Step 1: NodeConfig lookup
    config: NodeConfig | None = store.get(NodeConfig, node_id)
    if config is None:
        return None

    connectivity: ConnectivityEntity | None = None
    feature_set_names: list[str] = []
    raw_feature_sets: dict[str, Any] = {}
    reported_at: dict[str, dict[str, float]] = {}
    node_role: str | None = None
    motion: MotionObservation | None = None

    if node_registry is not None:
        node = node_registry.get(config.device_id)
        if node is not None:
            connectivity = _build_connectivity(node.connectivity)
            feature_set_names = list(node.feature_set_names)
            raw_feature_sets = node.get_all_feature_data()
            reported_at = node.get_all_reported_at()
            node_role = node.device_type
            motion = node.motion

    # Fallback: derive feature_set_names from raw data when the two
    # are out of sync (startup race — callback registered after first poll).
    if not feature_set_names and raw_feature_sets:
        feature_set_names = sorted(raw_feature_sets.keys())

    # Step 4: Hydrate feature set entities from raw dicts
    entities: dict[str, Any] = {}
    for feature_name in _FEATURE_TO_FIELD:
        raw = raw_feature_sets.get(feature_name)
        if feature_name in feature_set_names and raw is not None:
            entities[feature_name] = _hydrate_entity(feature_name, raw)
        else:
            entities[feature_name] = None

    # Step 5: Populate sync states from CommandsManager (if provided)
    sync_states: dict[str, dict[str, Any]] = {}
    if commands_manager is not None:
        psm = commands_manager.get_or_create(config.device_id)
        sync_states = psm.get_all_property_sync_states()

    # Step 6: Build ResolvedDevice.  ``device_type`` is the in-memory
    # Node-derived role, the single source of truth for a device's kind.
    # Devices that have never reported a role-bearing feature set surface as
    # ``"unknown"`` here for downstream display.
    return ResolvedDevice(
        node_id=config.node_id,
        device_id=config.device_id,
        name=config.name,
        commissioned_at=config.commissioned_at,
        device_type=node_role or "unknown",
        connectivity=connectivity,
        feature_set_names=feature_set_names,
        node_entity=entities.get(NODE_SET),
        pwr=entities.get("pwr"),
        raw_feature_sets=raw_feature_sets,
        sync_states=sync_states,
        motion=motion,
        reported_at=reported_at,
    )
