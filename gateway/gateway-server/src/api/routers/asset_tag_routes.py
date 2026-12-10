# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Asset-tags REST API router.

Endpoints:
- GET  /api/v1/asset-tags                   (list, paginated, position-augmented)
- GET  /api/v1/asset-tags/settings          (singleton)
- PUT  /api/v1/asset-tags/settings          (sparse update)
- GET  /api/v1/asset-tags/types             (the types the packs declare)
- PUT  /api/v1/asset-tags/{mac}/commission  (commission or re-type a tag)
- DELETE /api/v1/asset-tags/{mac}/commission (decommission a tag)
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from src.api.authz.require import min_role
from src.api.dependencies import (
    get_asset_tag_demo_sightings,
    get_asset_tag_registry,
    get_asset_tag_repo,
    get_asset_tag_settings_repo,
)
from src.core.asset_tags.use_cases.commands.commission_asset_tag import commission_asset_tag
from src.core.asset_tags.use_cases.commands.decommission_asset_tag import decommission_asset_tag
from src.core.asset_tags.use_cases.commands.update_asset_tag_settings import (
    update_asset_tag_settings_command,
)
from src.core.asset_tags.use_cases.queries.get_asset_tag_settings import (
    get_asset_tag_settings_query,
)
from src.core.asset_tags.use_cases.queries.get_asset_tag_types import get_asset_tag_types
from src.core.asset_tags.use_cases.queries.get_asset_tags import get_asset_tags_query
from src.core.asset_tags.use_cases.queries.get_tag_observations import get_tag_observations_query
from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import (
    AssetTagCommissioningRecord,
    AssetTagSettingsResponse,
    AssetTagSummary,
    AssetTagTypesResponse,
    ClearDemoSightingRequest,
    CommissionAssetTagRequest,
    DemoModeStatusResponse,
    DemoSighting,
    DemoSightingRequest,
    TagObservationsResponse,
    UpdateAssetTagSettingsRequest,
)
from src.core.auth.roles import Role
from src.core.devices.records import NodeConfig
from src.core.shared.clock import now as clock_now
from src.core.shared.pagination import PageParams  # noqa: TC001 (FastAPI resolves the route signature at runtime)
from src.infrastructure.config import get_settings
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, PaginatedList, envelope
from src.infrastructure.response.pagination import page_params_dependency
from src.infrastructure.store import Store, get_store

if TYPE_CHECKING:
    from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry
    from src.core.asset_tags.use_cases.services.tag_demo_sightings import TagDemoSightings
    from src.infrastructure.persistence.repositories.asset_tag_repository import AssetTagRepository
    from src.infrastructure.persistence.repositories.asset_tag_settings_repository import (
        AssetTagSettingsRepository,
    )

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/asset-tags", tags=["AssetTags"])


def build_asset_tag_types_router(response_model: type[AssetTagTypesResponse] = AssetTagTypesResponse) -> APIRouter:
    """``GET /api/v1/asset-tags/types``, answering with the model the product serves.

    The model is the one the packs give the ``asset_tag_types`` slot of
    ``PackRegistration.response_models``, or the core's, so a pack may serve
    an entry's fields under names of its own.
    """
    types_router = APIRouter(prefix="/api/v1/asset-tags", tags=["AssetTags"])

    @types_router.get(
        "/types",
        response_model=ApiResponse[response_model],  # type: ignore[valid-type]
        dependencies=[min_role(Role.VIEWER)],
    )
    async def list_asset_tag_types() -> ApiResponse[AssetTagTypesResponse]:
        """Return the hard-coded catalog of asset-tag types and their actions."""
        return envelope(get_asset_tag_types(response_model))

    return types_router


@router.get("", response_model=ApiResponse[PaginatedList[AssetTagSummary]], dependencies=[min_role(Role.VIEWER)])
async def list_asset_tags(
    params: PageParams = Depends(page_params_dependency),
    registry: AssetTagRegistry = Depends(get_asset_tag_registry),
    settings_repo: AssetTagSettingsRepository = Depends(get_asset_tag_settings_repo),
    tag_repo: AssetTagRepository = Depends(get_asset_tag_repo),
    store: Store = Depends(get_store),
) -> ApiResponse[PaginatedList[AssetTagSummary]]:
    """List every known asset tag, post-threshold, with optional position."""
    threshold_dbm = settings_repo.get_or_create_default().gw_rssi_threshold_dbm
    return envelope(
        get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=threshold_dbm,
            offset=params.offset,
            limit=params.limit,
            repo=tag_repo,
            now=clock_now(),
            sort=params.sort,
            order=params.order or "asc",
        )
    )


@router.get("/settings", response_model=ApiResponse[AssetTagSettingsResponse], dependencies=[min_role(Role.VIEWER)])
async def get_asset_tag_settings(
    repo: AssetTagSettingsRepository = Depends(get_asset_tag_settings_repo),
) -> ApiResponse[AssetTagSettingsResponse]:
    """Read the singleton asset-tag settings row."""
    return envelope(get_asset_tag_settings_query(repo=repo))


@router.put("/settings", response_model=ApiResponse[AssetTagSettingsResponse], dependencies=[min_role(Role.OPERATOR)])
async def update_asset_tag_settings(
    request_body: UpdateAssetTagSettingsRequest,
    repo: AssetTagSettingsRepository = Depends(get_asset_tag_settings_repo),
) -> ApiResponse[AssetTagSettingsResponse]:
    """Sparse-update the asset-tag settings row."""
    return envelope(update_asset_tag_settings_command(request_body=request_body, repo=repo))


@router.get(
    "/{mac}/observations", response_model=ApiResponse[TagObservationsResponse], dependencies=[min_role(Role.VIEWER)]
)
async def get_tag_observations(
    mac: str,
    registry: AssetTagRegistry = Depends(get_asset_tag_registry),
    settings_repo: AssetTagSettingsRepository = Depends(get_asset_tag_settings_repo),
    store: Store = Depends(get_store),
) -> ApiResponse[TagObservationsResponse]:
    """List every node currently observing one tag, strongest-RSSI-first.

    404 for a MAC the registry has never seen; a known tag heard by nobody
    returns 200 with an empty list (the FE's degraded state needs the
    distinction). 422 for a malformed MAC.
    """
    threshold_dbm = settings_repo.get_or_create_default().gw_rssi_threshold_dbm
    try:
        result = get_tag_observations_query(registry=registry, store=store, mac=mac, threshold_dbm=threshold_dbm)
    except ValueError as exc:
        raise ApiError(
            status=422,
            title="Unprocessable Entity",
            detail=str(exc),
            type_uri="urn:problem-type:invalid-mac",
        ) from exc
    except LookupError as exc:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=str(exc),
            type_uri="urn:problem-type:asset-tag-not-found",
        ) from exc
    return envelope(result)


@router.put(
    "/{mac}/commission", response_model=ApiResponse[AssetTagCommissioningRecord], dependencies=[min_role(Role.OPERATOR)]
)
async def commission_asset_tag_endpoint(
    mac: str,
    request_body: CommissionAssetTagRequest,
    repo: AssetTagRepository = Depends(get_asset_tag_repo),
) -> ApiResponse[AssetTagCommissioningRecord]:
    """Commission or re-type an asset tag.

    Idempotent upsert — commissioning an already-commissioned tag updates
    its type and label.  Returns the persisted commissioning record.
    """
    return envelope(commission_asset_tag(mac=mac, request=request_body, repo=repo))


@router.delete(
    "/{mac}/commission",
    status_code=204,
    response_class=Response,
    response_model=None,
    dependencies=[min_role(Role.OPERATOR)],
)
async def decommission_asset_tag_endpoint(
    mac: str,
    repo: AssetTagRepository = Depends(get_asset_tag_repo),
) -> None:
    """Remove a tag's commissioning record (returns 204 No Content).

    Returns 404 when the MAC has no commissioned row.
    """
    try:
        decommission_asset_tag(mac=mac, repo=repo)
    except LookupError as exc:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=str(exc),
            type_uri="urn:problem-type:asset-tag-not-found",
        ) from exc


# ── Demo Mode Endpoints ────────────────────────────────────────────────────
# GET /demo is always available (returns enabled: false when flag is off).
# POST /demo/sightings and DELETE /demo/sightings return 403 when flag is off.


def _resolve_demo_device_id(store: Store, node_or_device_id: str) -> str | None:
    """Resolve a demo-sighting target to the device_id the poll merge keys by.

    ``TagDemoSightings.merge_into`` is queried with ``result.device_id``
    (the mesh MAC), while ``NodeConfig`` is keyed by ``node_id``
    (e.g. ``node-<device>``) — the two id spaces differ on real fleets.
    Accept either form and always store under the device_id, so injected
    sightings actually merge into the device's next poll.
    """
    cfg = store.get(NodeConfig, node_or_device_id)
    if cfg is not None:
        return str(cfg.device_id)
    for candidate in store.get_all(NodeConfig):
        if candidate.device_id == node_or_device_id:
            return str(candidate.device_id)
    return None


@router.get("/demo", response_model=ApiResponse[DemoModeStatusResponse], dependencies=[min_role(Role.VIEWER)])
async def get_demo_mode_status(
    demo_sightings: TagDemoSightings | None = Depends(get_asset_tag_demo_sightings),
) -> ApiResponse[DemoModeStatusResponse]:
    """Return demo-mode status and current simulated sightings.

    Always returns 200. When TAG_DEMO_MODE is off, returns
    ``{enabled: false, sightings: []}``.
    """
    settings = get_settings()
    if not settings.TAG_DEMO_MODE or demo_sightings is None:
        return envelope(DemoModeStatusResponse(enabled=False, sightings=[]))

    sightings = [
        DemoSighting(tag_mac=s.tag_mac, node_id=s.node_id, rssi_dbm=s.rssi_dbm) for s in demo_sightings.list()
    ]
    return envelope(DemoModeStatusResponse(enabled=True, sightings=sightings))


@router.post("/demo/sightings", response_model=ApiResponse[DemoModeStatusResponse], dependencies=[min_role(Role.OWNER)])
async def inject_demo_sighting(
    body: DemoSightingRequest,
    demo_sightings: TagDemoSightings | None = Depends(get_asset_tag_demo_sightings),
    store: Store = Depends(get_store),
) -> ApiResponse[DemoModeStatusResponse]:
    """Inject a simulated tag sighting.

    Returns 403 when TAG_DEMO_MODE is off. Returns 422 when the nodeId
    is not known to this gateway. Idempotent: injecting the same
    (tagMac, nodeId) pair overwrites its RSSI.
    """
    settings = get_settings()
    if not settings.TAG_DEMO_MODE or demo_sightings is None:
        raise ApiError(
            status=403,
            title="Forbidden",
            detail="TAG_DEMO_MODE is not enabled on this gateway.",
            type_uri="urn:problem-type:demo-mode-disabled",
        )

    device_id = _resolve_demo_device_id(store, body.node_id)
    if device_id is None:
        raise ApiError(
            status=422,
            title="Unprocessable Entity",
            detail=f"Node '{body.node_id}' is not known to this gateway.",
            type_uri="urn:problem-type:unknown-node",
        )

    demo_sightings.add(
        tag_mac=body.tag_mac,
        node_id=device_id,
        rssi_dbm=body.rssi_dbm,
    )

    sightings = [
        DemoSighting(tag_mac=s.tag_mac, node_id=s.node_id, rssi_dbm=s.rssi_dbm) for s in demo_sightings.list()
    ]
    return envelope(DemoModeStatusResponse(enabled=True, sightings=sightings))


@router.delete(
    "/demo/sightings", response_model=ApiResponse[DemoModeStatusResponse], dependencies=[min_role(Role.OWNER)]
)
async def clear_demo_sightings(
    body: ClearDemoSightingRequest | None = None,
    demo_sightings: TagDemoSightings | None = Depends(get_asset_tag_demo_sightings),
    store: Store = Depends(get_store),
) -> ApiResponse[DemoModeStatusResponse]:
    """Clear one or all simulated sightings.

    With ``{tagMac, nodeId}`` body: remove that specific sighting.
    With empty body (or ``{}``): clear all sightings.
    Returns 403 when TAG_DEMO_MODE is off.
    """
    settings = get_settings()
    if not settings.TAG_DEMO_MODE or demo_sightings is None:
        raise ApiError(
            status=403,
            title="Forbidden",
            detail="TAG_DEMO_MODE is not enabled on this gateway.",
            type_uri="urn:problem-type:demo-mode-disabled",
        )

    if body is not None and body.tag_mac is not None and body.node_id is not None:
        # Sightings are stored under device_id; accept either id form
        # (falling back to the raw value for entries stored pre-resolution).
        device_id = _resolve_demo_device_id(store, body.node_id) or body.node_id
        demo_sightings.remove(tag_mac=body.tag_mac, node_id=device_id)
    else:
        demo_sightings.clear()

    sightings = [
        DemoSighting(tag_mac=s.tag_mac, node_id=s.node_id, rssi_dbm=s.rssi_dbm) for s in demo_sightings.list()
    ]
    return envelope(DemoModeStatusResponse(enabled=True, sightings=sightings))
