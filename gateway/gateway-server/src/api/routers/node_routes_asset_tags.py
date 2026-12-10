# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Per-node asset-tag endpoint.

Mounted under the existing ``nodes_router`` (prefix /api/v1/nodes).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends

from src.api.authz.require import min_role
from src.api.dependencies import get_asset_tag_registry, get_asset_tag_settings_repo
from src.core.asset_tags.use_cases.queries.get_node_asset_tags import (
    get_node_asset_tags_query,
)
from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import NodeAssetTagsResponse
from src.core.auth.roles import Role
from src.core.devices.node_queries import get_config
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry
    from src.infrastructure.persistence.repositories.asset_tag_settings_repository import (
        AssetTagSettingsRepository,
    )

log = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "/{node_id}/asset-tags",
    response_model=ApiResponse[NodeAssetTagsResponse],
    dependencies=[min_role(Role.VIEWER)],
)
async def get_node_asset_tags(
    node_id: str,
    registry: AssetTagRegistry = Depends(get_asset_tag_registry),
    repo: AssetTagSettingsRepository = Depends(get_asset_tag_settings_repo),
    store: Any = Depends(get_store),
) -> ApiResponse[NodeAssetTagsResponse]:
    """List asset tags currently observed by a single node."""
    cfg = get_config(store, node_id)
    if cfg is None:
        raise ApiError(
            status=404,
            title="Not Found",
            detail=f"Node '{node_id}' not found",
            type_uri="urn:problem-type:node-not-found",
        )

    threshold_dbm = repo.get_or_create_default().gw_rssi_threshold_dbm
    return envelope(
        get_node_asset_tags_query(
            node_id=cfg.device_id,
            registry=registry,
            threshold_dbm=threshold_dbm,
        )
    )
