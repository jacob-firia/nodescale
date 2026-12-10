# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI dependency factories for asset-tag endpoints."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import Depends, Request

from src.api.dependencies._resolver import _resolve_from_state
from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry
from src.infrastructure.database import get_db
from src.infrastructure.persistence.repositories.asset_tag_repository import (
    AssetTagRepository,
)
from src.infrastructure.persistence.repositories.asset_tag_settings_repository import (
    AssetTagSettingsRepository,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.core.asset_tags.use_cases.services.tag_demo_sightings import TagDemoSightings


async def get_asset_tag_registry(request: Request) -> AssetTagRegistry:
    """Resolve the AssetTagRegistry singleton from app.state."""
    return _resolve_from_state(request, "asset_tag_registry", AssetTagRegistry)


def get_asset_tag_settings_repo(
    db: Session = Depends(get_db),
) -> AssetTagSettingsRepository:
    """Construct an AssetTagSettingsRepository bound to the request DB session."""
    return AssetTagSettingsRepository(db)


def get_asset_tag_repo(
    db: Session = Depends(get_db),
) -> AssetTagRepository:
    """Construct an AssetTagRepository bound to the request DB session."""
    return AssetTagRepository(db)


async def get_asset_tag_demo_sightings(request: Request) -> TagDemoSightings | None:
    """Resolve the TagDemoSightings singleton from app.state.

    Returns None when TAG_DEMO_MODE is off (the attribute is not set on
    app.state in that case). Route handlers should check for None and
    return 403 when the flag is off.
    """
    return getattr(request.app.state, "tag_demo_sightings", None)
