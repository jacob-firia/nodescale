# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI router for Advanced Property Editor endpoints."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends, Request

from src.api.authz.require import min_role
from src.core.auth.roles import Role

if TYPE_CHECKING:
    from src.core.devices.use_cases.property_sync_manager import CommandsManager
    from src.infrastructure.store.store import Store
    from src.mesh.service import MeshService

from src.api.dependencies import get_commands_manager, get_mesh_service, get_node_registry
from src.api.dependencies.read_model_deps import get_summary_invalidator
from src.api.routers.commissioned_write_guard import refuse_unaudited_commissioned_write
from src.core.devices.exceptions.calibration_exceptions import InvalidPropertyValueError
from src.core.devices.node_queries import get_config
from src.core.devices.schemas.advanced_schemas import (
    AdvancedSchemaResponse,
    AdvancedValuesResponse,
    RefreshAdvancedValuesRequest,
    SetPropertyRequest,
    SetPropertyResponse,
)
from src.core.devices.use_cases.commands.set_device_properties import set_single_property
from src.core.devices.use_cases.queries.device_resolver import ResolvedDevice, resolve_device
from src.core.devices.use_cases.queries.get_advanced_schema import get_advanced_schema as build_advanced_schema
from src.core.devices.use_cases.queries.get_advanced_schema import learned_set_views
from src.core.devices.use_cases.queries.get_advanced_values import build_values_response, learned_access
from src.core.devices.use_cases.queries.refresh_advanced_values import (
    refresh_advanced_values as refresh_advanced_values_query,
)
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.store import get_store
from src.mesh import PropAccess

log = logging.getLogger(__name__)

router = APIRouter(tags=["Advanced Properties"])


@router.get(
    "/{node_id}/advanced/schema",
    response_model=ApiResponse[AdvancedSchemaResponse],
    dependencies=[min_role(Role.VIEWER)],
)
async def get_advanced_schema(
    node_id: str,
    request: Request,
    store: Store = Depends(get_store),
    node_registry: Any = Depends(get_node_registry),
) -> ApiResponse[AdvancedSchemaResponse]:
    """Get the property schema for all feature sets on a node.

    Each set present on the node is described from the gateway's compiled
    data model, or, for a set the node's application bundle declares, from the
    bundle the gateway learned at upload, with its display hints. Each set's
    ``origin`` says which.
    """
    resolved = resolve_device(node_id, store, node_registry=node_registry)
    if not resolved:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node {node_id} not found",
            type_uri="urn:problem-type:node-not-found",
        )
    learned_schema_service = getattr(request.app.state, "learned_schema_service", None)
    return envelope(build_advanced_schema(resolved, node_id, learned_set_views(learned_schema_service, resolved)))


def _spec_read_only(service: Any, resolved: ResolvedDevice, feature_set: str, prop_name: str) -> bool:
    """Whether a writable property of a learned set is one the bundle's spec keeps from operators."""
    view = learned_set_views(service, resolved).get(feature_set)
    prop = view.feature_set.get_prop_by_name(prop_name) if view is not None else None
    if prop is None or view is None:
        return False
    return bool(prop.access & PropAccess.WRITE) and not learned_access(prop, view)[0]


@router.get(
    "/{node_id}/advanced/values",
    response_model=ApiResponse[AdvancedValuesResponse],
    dependencies=[min_role(Role.VIEWER)],
)
async def get_advanced_values(
    node_id: str,
    request: Request,
    store: Store = Depends(get_store),
    node_registry: Any = Depends(get_node_registry),
    commands_manager: CommandsManager = Depends(get_commands_manager),
    mesh_service: MeshService = Depends(get_mesh_service),
) -> ApiResponse[AdvancedValuesResponse]:
    """Get current property values and sync states for a node.

    Returns the current reported values from the device along with any
    pending desired values and their sync status.
    """
    resolved = resolve_device(
        node_id,
        store,
        node_registry=node_registry,
        commands_manager=commands_manager,
    )
    if not resolved:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node {node_id} not found",
            type_uri="urn:problem-type:node-not-found",
        )

    learned = learned_set_views(getattr(request.app.state, "learned_schema_service", None), resolved)
    return envelope(
        build_values_response(resolved, poll_interval_sec=mesh_service.poll_interval_sec(), learned=learned)
    )


@router.post(
    "/{node_id}/advanced/refresh",
    response_model=ApiResponse[AdvancedValuesResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def refresh_advanced_values(
    node_id: str,
    request: Request,
    body: RefreshAdvancedValuesRequest | None = None,
    store: Store = Depends(get_store),
    mesh_service: MeshService = Depends(get_mesh_service),
    node_registry: Any = Depends(get_node_registry),
    commands_manager: CommandsManager = Depends(get_commands_manager),
) -> ApiResponse[AdvancedValuesResponse]:
    """Poll the device immediately and return fresh property values.

    With no body the device reports every property (``fget``). With
    ``targets`` it reports exactly those, fresh and regardless of deadband, in
    one round trip — the read an operator wants when checking that one write
    landed on a row twelve hops out. A 504 means the device did not answer;
    the twin is never served as "refreshed" without an answer behind it.
    """
    config = get_config(store, node_id)
    if not config:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node {node_id} not found",
            type_uri="urn:problem-type:node-not-found",
        )
    return envelope(
        await refresh_advanced_values_query(
            node_id,
            config.device_id,
            mesh_service,
            store,
            node_registry,
            commands_manager,
            partial(
                build_values_response,
                poll_interval_sec=mesh_service.poll_interval_sec(),
                learned_service=getattr(request.app.state, "learned_schema_service", None),
            ),
            targets=body.targets if body is not None else None,
        )
    )


@router.patch(
    "/{node_id}/advanced/properties/{feature_set}/{property_name}",
    response_model=ApiResponse[SetPropertyResponse],
    dependencies=[min_role(Role.OPERATOR)],
)
async def set_advanced_property(
    node_id: str,
    feature_set: str,
    property_name: str,
    request: SetPropertyRequest,
    http_request: Request,
    store: Store = Depends(get_store),
    node_registry: Any = Depends(get_node_registry),
    mesh_service: MeshService = Depends(get_mesh_service),
    invalidate_summary: Any = Depends(get_summary_invalidator),
) -> ApiResponse[SetPropertyResponse]:
    """Set a property value on a node.

    Validates the feature set, property name, access permissions, and value type
    before queueing the property change for synchronization with the device. A
    property of a learned set that the bundle's ``spec.cbor`` marks
    ``writable: false`` is refused here as read-only, as the schema serves it.
    """
    refuse_unaudited_commissioned_write(node_id, {feature_set: (property_name,)})
    resolved = resolve_device(node_id, store, node_registry=node_registry)
    if resolved is not None and _spec_read_only(
        getattr(http_request.app.state, "learned_schema_service", None), resolved, feature_set, property_name
    ):
        raise InvalidPropertyValueError(f"Property is read-only: {property_name}")
    # Attribution: the advanced properties page is operator-driven.
    # Imports stay function-local to keep the router module's top-level
    # imports independent of the observability context.
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )
    from src.infrastructure.server.request_context import (
        get_actor,
        get_auth_source,
        get_client_ip,
        get_request_id,
    )

    result = set_single_property(
        store,
        mesh_service,
        node_id,
        feature_set,
        property_name,
        request.value,
        source=(SourceKind.OPERATOR, SourceSubsystem.ADVANCED_PROPERTY_PAGE),
        request_id=get_request_id(),
        source_actor=get_actor(),
        client_ip=get_client_ip(),
        auth_source=get_auth_source(),
        on_desired_recorded=invalidate_summary,
    )

    # Offline-gating may produce status="failed" in-band with a
    # named-property message on failed_properties["_node"]. Use that message
    # so the UI can render an actionable "device is offline" reason.
    if result.status == "failed":
        node_errors = result.failed_properties.get("_node") or []
        message = "; ".join(node_errors) if node_errors else (f"Property {feature_set}.{property_name} rejected")
        log.info(
            "Rejected property change for %s: %s.%s = %s (reason: %s)",
            node_id,
            feature_set,
            property_name,
            result.value,
            message,
        )
    else:
        message = f"Property {feature_set}.{property_name} queued for synchronization"
        log.info("Queued property change for %s: %s.%s = %s", node_id, feature_set, property_name, result.value)

    return envelope(
        SetPropertyResponse(
            node_id=node_id,
            feature_set=feature_set,
            property_name=property_name,
            status=result.status,
            message=message,
            sync_state=result.sync_state,
            failed_properties=result.failed_properties,
            timestamp=datetime.now(UTC),
        )
    )
