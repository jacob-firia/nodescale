# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node mutation endpoints (PUT/DELETE)."""

from __future__ import annotations

import contextlib
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends

from src.api.authz.require import min_role
from src.api.dependencies import (
    get_alarm_config_cache,
    get_alarm_registry,
    get_audit_log_repo,
    get_device_event_log,
    get_device_registry,
    get_mesh_service,
    get_node_registry,
    get_node_service,
    get_rollout_membership,
    get_temp_trends_registry,
    get_view_model_cache,
)
from src.api.dependencies.node_deps import get_device_removed_hooks
from src.api.dependencies.read_model_deps import get_summary_invalidator
from src.api.routers.commissioned_write_guard import refuse_unaudited_commissioned_write
from src.api.schemas import (  # noqa: TC001 — FastAPI needs these at runtime for body parsing
    NodeCommissionedRequest,
    NodeDetachedRequest,
    NodePropertiesUpdateRequest,
    NodeRenameRequest,
)
from src.api.service_state import NoServiceStateError
from src.core.auth.roles import Role
from src.core.commissioning.use_cases.commands.commission_device import (
    bulk_delete_offline,
    delete_device_fully,
)
from src.core.devices.exceptions import NodeNotFoundError
from src.core.devices.rules.device_classification import agent_may_put_in_service, takes_service_state
from src.core.devices.schemas.responses import (
    BulkDeleteOfflineResponse,
    DecommissioningResponse,
    NodeCommissionedResponse,
    NodeDetachedResponse,
    NodePropertiesUpdateResponse,
    NodeRenameResponse,
)
from src.core.devices.use_cases.commands.rename_node import rename_node_command
from src.core.devices.use_cases.commands.set_commissioned import set_commissioned
from src.core.devices.use_cases.commands.set_device_properties import set_device_properties
from src.core.devices.use_cases.commands.update_metadata import toggle_detached
from src.core.devices.use_cases.queries.device_resolver import resolve_device
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.infrastructure.errors.base_exceptions import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.server.request_context import get_actor, get_auth_source, is_agent_request
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from src.core.devices.use_cases.node_service import NodeService
    from src.infrastructure.store.store import Store
    from src.mesh.service import MeshService

log = logging.getLogger(__name__)

router = APIRouter()


@router.put(
    "/{node_id}/name", response_model=ApiResponse[NodeRenameResponse], dependencies=[min_role(Role.OPERATOR)]
)
async def update_node_name(
    node_id: str,
    body: NodeRenameRequest,
    node_service: NodeService = Depends(get_node_service),
    store: Store = Depends(get_store),
    audit_log: Any = Depends(get_audit_log_repo),
) -> ApiResponse[NodeRenameResponse]:
    """Update node display name."""
    return envelope(
        rename_node_command(
            node_id,
            body.name,
            node_service,
            store,
            actor=get_actor(),
            auth_source=get_auth_source(),
            audit_log=audit_log,
        )
    )


@router.patch(
    "/{node_id}/detached",
    response_model=ApiResponse[NodeDetachedResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def update_node_detached(
    node_id: str,
    body: NodeDetachedRequest,
    node_service: NodeService = Depends(get_node_service),
    store: Store = Depends(get_store),
    mesh_service: MeshService = Depends(get_mesh_service),
) -> ApiResponse[NodeDetachedResponse]:
    """Toggle detached config mode for a node."""
    toggle_detached(store, mesh_service, node_id, body.is_detached)

    with contextlib.suppress(NodeNotFoundError):
        node_service.update_node_detached(node_id, body.is_detached, updated_by="web_interface")

    mode = "enabled" if body.is_detached else "disabled"
    log.info("Detached config mode %s for node %s", mode, node_id)

    return envelope(
        NodeDetachedResponse(
            status="success",
            node_id=node_id,
            is_detached=body.is_detached,
            message=f"Detached config mode {mode}",
        )
    )


@router.patch(
    "/{node_id}/commissioned",
    response_model=ApiResponse[NodeCommissionedResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def update_node_commissioned(
    node_id: str,
    body: NodeCommissionedRequest,
    store: Store = Depends(get_store),
    mesh_service: MeshService = Depends(get_mesh_service),
    node_registry: Any = Depends(get_node_registry),
    audit_log: Any = Depends(get_audit_log_repo),
) -> ApiResponse[NodeCommissionedResponse]:
    """Put a node into service, or take it out of it.

    Non-destructive in both directions: the name, calibration, NV goals
    and history survive a withdrawal, so putting the node back in service is a
    toggle and not a re-commissioning.
    """
    resolved = resolve_device(node_id, store, node_registry=node_registry)
    if resolved is None:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node {node_id} not found",
            type_uri="urn:problem-type:node-not-found",
        )
    # A device kind declares whether its nodes have a service state
    # (DeviceKind.in_service_toggle); where they have none, offering the toggle
    # would be theatre.
    if not takes_service_state(resolved.device_type):
        raise NoServiceStateError(node_id, str(resolved.device_type))
    # An agent may put a node in service only where the kind says doing so moves
    # no hardware; a tool bug must never set hardware going. The checklist
    # offers the agent the same action under the same rule.
    if is_agent_request() and not agent_may_put_in_service(resolved.device_type):
        raise ApiError(
            status=403,
            title="Forbidden",
            detail=(
                f"An agent may not change whether {node_id} is in service: its kind does not declare "
                "that doing so moves no hardware. A person must do it."
            ),
            type_uri="urn:problem-type:agent-may-not-change-service",
        )

    actor = get_actor()
    result = set_commissioned(
        store,
        mesh_service,
        node_id,
        commissioned=body.is_commissioned,
        actor=actor,
        source=(SourceKind.OPERATOR, SourceSubsystem.DEVICE_CONTROL_TAB),
        audit_log=audit_log,
        reason=body.reason,
    )

    state = "in service" if result.commissioned else "out of service"
    log.info(
        "Node %s is now %s (by %s, device write %s)",
        node_id,
        state,
        actor,
        result.device_write_status,
    )

    return envelope(
        NodeCommissionedResponse(
            status="success",
            node_id=node_id,
            is_commissioned=result.commissioned,
            commissioned_by=result.commissioned_by,
            device_write_status=result.device_write_status,
            message=f"Node {node_id} is now {state}",
        )
    )


@router.put(
    "/{node_id}/properties",
    response_model=ApiResponse[NodePropertiesUpdateResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def update_node_properties(
    node_id: str,
    body: NodePropertiesUpdateRequest,
    store: Store = Depends(get_store),
    mesh_service: MeshService = Depends(get_mesh_service),
    invalidate_summary: Any = Depends(get_summary_invalidator),
) -> ApiResponse[NodePropertiesUpdateResponse]:
    """Set arbitrary properties on a node.

    Arbitrary except one. `node.commissioned` decides whether a node's
    firmware will let it move, so changing it means recording who did it and
    why — and that is what `PATCH /{id}/commissioned` is. Accepted here it
    would move the device with no actor, no reason and no audit row, past the
    confirm dialog that exists because putting a node back in service can set
    its hardware going.
    """
    refuse_unaudited_commissioned_write(node_id, body.properties)

    log.info("Setting properties for node %s: %s", node_id, body.properties)
    from src.infrastructure.server.request_context import get_client_ip, get_request_id

    result = set_device_properties(
        store,
        mesh_service,
        node_id,
        body.properties,
        source=(body.source_kind, body.source_subsystem),
        request_id=get_request_id(),
        source_actor=get_actor(),
        client_ip=get_client_ip(),
        auth_source=get_auth_source(),
        on_desired_recorded=invalidate_summary,
    )

    # An invalid property is not a state, it is a bad request. Unknown
    # name, wrong type, non-writable access — none of it is deliverable by anyone,
    # so it must not ride inside a 200 alongside the writes that were accepted.
    # A refusal because the device is offline is different and stays a 200: the
    # pending model owns it and will deliver on reconnect.
    if result.invalid_properties:
        named = sorted(
            (feature_set, reason) for feature_set, reasons in result.invalid_properties.items() for reason in reasons
        )
        raise ApiError(
            status=422,
            title="Invalid Property Write",
            detail=(
                f"Rejected {len(named)} propert{'y' if len(named) == 1 else 'ies'}: "
                + "; ".join(f"{fs}: {reason}" for fs, reason in named)
            ),
            type_uri="urn:problem-type:invalid-property-write",
            errors=[{"featureSet": fs, "reason": reason} for fs, reason in named],
        )

    return envelope(
        NodePropertiesUpdateResponse(
            status=result.status,
            message=f"Properties {result.status} for node {node_id}",
            applied_properties=result.applied_properties,
            failed_properties=result.failed_properties,
            timestamp=datetime.now(UTC),
            sync_states=result.sync_states,
        )
    )


@router.post(
    "/bulk/delete-offline",
    response_model=ApiResponse[BulkDeleteOfflineResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def bulk_delete_offline_nodes(
    store: Store = Depends(get_store),
    node_service: NodeService = Depends(get_node_service),
    alarm_registry: Any = Depends(get_alarm_registry),
    device_registry: Any = Depends(get_device_registry),
    alarm_config_cache: Any = Depends(get_alarm_config_cache),
    temp_trends_registry: Any = Depends(get_temp_trends_registry),
    device_event_log: Any = Depends(get_device_event_log),
    view_model_cache: Any = Depends(get_view_model_cache),
    mesh_service: Any = Depends(get_mesh_service),
    rollout_membership: Any = Depends(get_rollout_membership),
    device_removed_hooks: Any = Depends(get_device_removed_hooks),
    node_registry: Any = Depends(get_node_registry),
) -> ApiResponse[BulkDeleteOfflineResponse]:
    """Delete all offline nodes from the system."""
    deleted_count = bulk_delete_offline(
        store,
        node_service,
        alarm_registry,
        device_registry,
        alarm_config_cache,
        temp_trends_registry,
        device_event_log,
        view_model_cache,
        mesh_service,
        rollout_membership,
        node_registry,
        on_removed=device_removed_hooks,
    )
    log.warning("Bulk delete offline: removed %d node(s)", deleted_count)
    if deleted_count == 0:
        return envelope(BulkDeleteOfflineResponse(deleted_count=0, message="No offline nodes found"))
    noun = "node" if deleted_count == 1 else "nodes"
    return envelope(
        BulkDeleteOfflineResponse(
            deleted_count=deleted_count,
            message=f"Successfully deleted {deleted_count} offline {noun}",
        )
    )


@router.delete(
    "/{node_id}", response_model=ApiResponse[DecommissioningResponse], dependencies=[min_role(Role.OPERATOR)]
)
async def decommission_node(
    node_id: str,
    store: Store = Depends(get_store),
    node_service: NodeService = Depends(get_node_service),
    alarm_registry: Any = Depends(get_alarm_registry),
    device_registry: Any = Depends(get_device_registry),
    alarm_config_cache: Any = Depends(get_alarm_config_cache),
    temp_trends_registry: Any = Depends(get_temp_trends_registry),
    device_event_log: Any = Depends(get_device_event_log),
    view_model_cache: Any = Depends(get_view_model_cache),
    mesh_service: Any = Depends(get_mesh_service),
    rollout_membership: Any = Depends(get_rollout_membership),
    device_removed_hooks: Any = Depends(get_device_removed_hooks),
) -> ApiResponse[DecommissioningResponse]:
    """Decommission a node, removing it from the system."""
    log.info("Decommissioning node %s", node_id)
    delete_device_fully(
        store,
        node_service,
        alarm_registry,
        device_registry,
        alarm_config_cache,
        temp_trends_registry,
        device_event_log,
        view_model_cache,
        mesh_service,
        rollout_membership,
        node_id,
        on_removed=device_removed_hooks,
    )
    return envelope(
        DecommissioningResponse(
            status="success",
            message=f"Node {node_id} successfully decommissioned",
        )
    )
