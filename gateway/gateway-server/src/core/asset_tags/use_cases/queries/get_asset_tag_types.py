# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""GET /api/v1/asset-tags/types query module.

Lists the types the product's packs declare (``PackRegistration.tag_types``),
in the order they declare them. No database access required.
"""

from __future__ import annotations

from src.core.asset_tags.constants import AssetTagType
from src.core.asset_tags.tag_types import TAG_TYPES
from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import AssetTagTypesResponse


def get_asset_tag_types(model: type[AssetTagTypesResponse] = AssetTagTypesResponse) -> AssetTagTypesResponse:
    """Return the declared types; a product whose packs declare none has none.

    *model* is the response the product serves (a pack's subclass, or the
    core's). Each entry is filled by field name, so a pack's model may carry a
    field under a wire name of its own.
    """
    types = [
        {
            "id": AssetTagType(value),
            "display_name": action.display_name or value,
            "description": action.description,
            "preset": action.preset,
            "lights_lamp": action.lights_lamp,
        }
        for value, action in TAG_TYPES.all().items()
    ]
    return model.model_validate({"types": types})
