# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""PUT /api/v1/asset-tags/{mac}/commission command module."""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.asset_tags.constants import AssetTagType
from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import (
    AssetTagCommissioningRecord,
    CommissionAssetTagRequest,
)

if TYPE_CHECKING:
    from src.core.asset_tags.ports import AssetTagRepoPort


def commission_asset_tag(
    *,
    mac: str,
    request: CommissionAssetTagRequest,
    repo: AssetTagRepoPort,
) -> AssetTagCommissioningRecord:
    """Commission or re-type an asset tag.

    Idempotent upsert: commissioning an already-commissioned tag updates
    its type and label without error. An empty string label is normalised
    to None so the column stays NULL when unused.
    """
    label = request.label if request.label else None
    row = repo.upsert(mac, type=request.type.value, label=label)
    return AssetTagCommissioningRecord(
        mac=row.mac,
        type=AssetTagType(row.type),
        label=row.label,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
